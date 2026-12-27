import java.io.*;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.concurrent.TimeUnit;

/** One module-local session. stdin is the writer's permission to continue,
 * stdout only carries status. The PCM socket is private to this process pair. */
public final class MicSession {
    private static final String SOURCE="/data/adb/modules/mipad_dptouch_fullsplit_local/lib/libmic-source.so";
    private static final String OWNER="com.milink.service";
    private static final String DISPLAY="dumpsys -t 2 activity activities | grep -q " +
        "'topResumedActivity=.*com.milink.service/com.milink.dpin.ui.display.DisplayModeActivity ' && echo display";
    private static final String PROFILE="echo \"$(getprop ro.product.device) $(getprop ro.product.model) $(getprop ro.build.version.sdk)\"\n"+
        "dumpsys -t 3 package com.milink.service | sed -n 's/^[ ]*versionName=//p' | head -1";
    private static final String GUARDS=
        "echo owner=$(pidof "+OWNER+")\n"+DISPLAY+"\n"+
        "dumpsys -t 2 audio | awk '/- Mode owner:/{r=1;n=0}r&&++n<=10 && /- Pid:|- Package:|Recording active:/{print} /Actual mode =|mic mute FromSwitch/{print}'\n"+
        "dumpsys -t 2 telephony.registry | grep -E '^ *mCallState='\n"+
        "dumpsys -t 2 telecom | awk '/^  mCalls:/{getline; if ($0~/^  [^ ]|^[[:space:]]*$/) print \"empty\"; else print \"busy\"}'\n"+
        "dumpsys -t 2 media.audio_policy | grep -E '\"Built-In Mic\"; \\{AUDIO_DEVICE_IN_BUILTIN_MIC,' | "+
        "sed -E 's/^.*Port ID: ([0-9]+);.*$/port=\\1/g' | sort -u";
    private static final String LOGS="logcat -b main -d -v epoch -s AHAL_DpinMute AHAL_StreamOutDpin | "+
        "grep -E 'changed to on|change to off|changed to off|start: out|stop: out|setConnState:' | tail -14";
    private static final String ROUTE="pidof "+OWNER+"\n"+
        "cmd package list packages -U com.milink.service | awk '$1==\"package:com.milink.service\" {sub(/^uid:/,\"\",$2);print $2}'\n"+
        "dumpsys -t 3 media.audio_flinger | awk '/AUDIO_DPIN_(CONN_)?STATE=/ {"+
        "k=substr($1,1,2) ($NF~/CONN/?\"link\":\"play\"); t=$1 \" \" $2; "+
        "if (t>last[k]) {last[k]=t;row[k]=t \" \" $4 \" \" $NF} "+
        "else if(t==last[k]) row[k]=\"ambiguous\"} END {for(k in row) print row[k]}'";
    private static native boolean begin(int port);
    private static native boolean fill(byte[] block);
    private static native boolean send(byte[] block);
    private static native void end();

    private static long ms() {return System.nanoTime()/1000000;}
    private volatile long heartbeat;
    private volatile boolean stop, done;
    private volatile String stopReason="STOP";
    private String profile;
    private Object audio;
    private Method set;

    private static void notifyMac(String code) {
        System.out.println("MIPAD "+code);
        System.out.flush();
    }

    private static String query(String fixed) throws Exception {
        Process p=new ProcessBuilder("/system/bin/sh","-c",fixed).start();
        try {
            p.getOutputStream().close();
            if (!p.waitFor(4,TimeUnit.SECONDS) || p.exitValue()!=0) throw new IOException();
            InputStream in=p.getInputStream();
            byte[] buf=new byte[3968];
            int n=0,r;
            while(n<buf.length && (r=in.read(buf,n,buf.length-n))>0) n+=r;
            if (n==buf.length) throw new IOException();
            return new String(buf,0,n,StandardCharsets.US_ASCII).trim();
        } finally {
            p.destroyForcibly();
        }
    }

    private static SessionPolicy.Events events() throws Exception {
        return new SessionPolicy.Events(query(LOGS));
    }
    private static SessionPolicy.Route route() throws Exception {
        return SessionPolicy.Route.parse(query(ROUTE),System.currentTimeMillis(),java.time.ZoneId.systemDefault());
    }
    private int port() throws Exception {
        return SessionPolicy.check(profile+"\n"+query(GUARDS));
    }
    private boolean authorized() {
        return !stop && heartbeat!=0 && ms()-heartbeat<1400;
    }
    private void terminate(String why) {
        if (!stop) stopReason=why;
        stop=true;
    }
    private static void daemon(Runnable work) {
        Thread t=new Thread(work);
        t.setDaemon(true);
        t.start();
    }
    private void watchMac() {
        try {
            while (System.in.read()=='+') {
                heartbeat=ms();
                if (stop) return;
            }
        } catch(IOException ignored) {}
        terminate("STOP");
    }
    private void initRoute() throws Exception {
        Class.forName("android.os.Looper").getMethod("prepare").invoke(null);
        Class<?> am=Class.forName("android.media.AudioManager");
        audio=am.getConstructor().newInstance();
        set=am.getMethod("setParameters",String.class);
    }
    private void playback(boolean on) throws Exception {
        set.invoke(audio,on ? "AUDIO_DPIN_STATE=on" : "AUDIO_DPIN_STATE=off");
    }
    private void restore(SessionPolicy.Route previous,long earliest,long latest) {
        try {
            SessionPolicy.Route now=route();
            if (previous.sameSession(now) && now.playing && events().agreesWithStart(now)) {
                notifyMac("RESTORED");return;
            }
            if (now==null || !now.ownPause(previous,earliest,latest) || !events().stillPaused(now.command) ||
                !"display".equals(query(DISPLAY)) || !now.stillOwns(route())) {
                notifyMac("CHECK_OUTPUT");return;
            }
            playback(true);
            Thread.sleep(175);
            SessionPolicy.Route resumed=route();
            SessionPolicy.Events hardware=events();
            if (previous.sameSession(resumed) && resumed.command>now.command &&
                !hardware.live().isEmpty() && hardware.agreesWithStart(resumed)) {
                notifyMac("RESTORED");return;
            }
        } catch(Exception ignored) {}
        notifyMac("CHECK_OUTPUT");
    }

    private void watchRoute(int original, SessionPolicy.Route paused) {
        try {
            while(authorized()) {
                Thread.sleep(900);
                if (authorized() && (port()!=original || !events().stillPaused(paused.command) ||
                                     !paused.stillOwns(route()))) {
                    terminate("PRIVACY");return;
                }
            }
        } catch(Exception e) {terminate("PRIVACY");}
    }

    private void forward(int input) {
        byte[] data=new byte[960];
        long start=ms();
        boolean opened=false;
        try {
            if (!authorized() || !begin(input)) {terminate("INPUT");return;}
            opened=true;
            notifyMac("LIVE");
            int silent=0;
            while (authorized() && ms()-start<3600000L) {
                if (!fill(data)) {terminate("INPUT");break;}
                if (!authorized()) break;
                int peak=0;
                for (int i=0;i<data.length;i+=2) {
                    int v=(data[i+1]<<8)|(data[i]&255);
                    peak=Math.max(peak,Math.abs(v));
                }
                if (peak>0) silent=0;
                else if (++silent>=120) {terminate("SILENT");break;}
                if (!send(data)) {terminate("CONTROL");break;}
                Arrays.fill(data,(byte)0);
            }
            if (!stop) terminate("STOP");
        } finally {
            Arrays.fill(data,(byte)0);
            if (opened) end();
        }
    }

    private void drive() throws Exception {
        long starting=ms();
        daemon(this::watchMac);
        while (heartbeat==0 && !stop && ms()-starting<1800) Thread.sleep(15);
        if (!authorized()) return;
        profile=query(PROFILE);
        int input=port();
        if (input==0) {terminate("PRIVACY");return;}
        initRoute();
        if (!authorized() || !SOURCE.equals(new File(SOURCE).getCanonicalPath())) return;
        System.load(SOURCE);
        SessionPolicy.Route before=route();
        if (before==null || !events().agreesWithStart(before) || port()!=input || !authorized()) {
            terminate("ROUTE");return;
        }
        long earliest=System.currentTimeMillis(), latest=earliest;
        try {
            playback(false);
            latest=System.currentTimeMillis();
            Thread.sleep(270);
            SessionPolicy.Route paused=route();
            if (!authorized() || paused==null || !paused.ownPause(before,earliest,latest) ||
                !events().freshPause(paused.command) || port()!=input || !authorized()) {
                terminate("ROUTE");return;
            }
            daemon(()->watchRoute(input,paused));
            forward(input);
        } finally {
            stop=true;
            restore(before,earliest,latest);
        }
    }

    private void watchdog() {
        long born=ms();
        try {
            while (!done && !stop && ms()-born<3730000 &&
                   (heartbeat==0 ? ms()-born<3500 : authorized())) Thread.sleep(90);
            if (done) return;
            terminate("STOP");
            // Allow a bounded interval for the owner of the pause to restore DP.
            for (int i=0;i<75 && !done;i++) Thread.sleep(50);
        } catch(Exception ignored) {}
        if (!done) Runtime.getRuntime().halt(74);
    }

    public static void main(String[] args) {
        MicSession session=new MicSession();
        try {
            if (args.length!=0 ||
                !Integer.valueOf(2000).equals(Class.forName("android.os.Process").getMethod("myUid").invoke(null)))
                throw new IllegalArgumentException();
            daemon(session::watchdog);
            session.drive();
        } catch(Throwable e) {session.terminate("ERROR");}
        finally {
            session.stop=true;
            session.done=true;
            notifyMac(session.stopReason);
        }
    }
}
