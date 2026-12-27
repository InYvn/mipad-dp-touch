import java.util.ArrayList;
import java.util.List;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.Locale;

/** Decisions over public service status and filtered DP driver transition names. */
final class SessionPolicy {
    private SessionPolicy() {}

    static int check(String status) {
        int owner=0, candidate=0, input=0, calls=0, flags=0;
        try {
            for (String s: status.split("\n")) {
                s=s.trim();
                if (s.isEmpty()) continue;
                if (s.startsWith("owner=")) owner=Integer.parseInt(s.substring(6));
                else if (s.startsWith("- Pid: ")) candidate=Integer.parseInt(s.substring(7));
                else if (s.startsWith("port=")) {
                    int value=Integer.parseInt(s.substring(5));
                    if (value<1 || (input!=0 && input!=value)) return 0;
                    input=value;
                } else if (s.equals("mCallState=0")) calls++;
                else if (s.equals("display")) flags|=1;
                else if (s.equals("- Package: com.milink.service")) flags|=2;
                else if (s.equals("- Actual mode = MODE_IN_CALL")) flags|=4;
                else if (s.equals("mic mute FromSwitch=false FromRestrictions=false FromApi=false from system=false")) flags|=8;
                else if (s.equals("empty")) flags|=16;
                else if (s.equals("Recording active: false")) flags|=32;
                else if (s.equals("yingtian M367FC 37")) flags|=64;
                else if (s.equals("18.2.5.0.2611242004")) flags|=128;
                else return 0;
            }
        } catch (NumberFormatException e) { return 0; }
        return flags==255 && calls>0 && owner>0 && owner==candidate ? input : 0;
    }

    static final class Events {
        final List<String> timeline=new ArrayList<>();
        final List<String> stamps=new ArrayList<>();
        Events(String log) {
            for(String line:log.split("\n")) {
                String t=line.trim();
                if (t.isEmpty()) continue;
                String[] fields=t.split(" +",2);
                if (fields.length!=2 || !fields[0].matches("[0-9]{9,12}\\.[0-9]{3,9}")) continue;
                String tag=fields[1], key;
                if (tag.contains("AHAL_DpinMute:")) {
                    if (tag.endsWith("DPIN mute state changed to on")) key="mute";
                    else if (tag.endsWith("DPIN mute state will change to off after 100ms")) key="release";
                    else if (tag.endsWith("DPIN mute state changed to off")) key="open";
                    else continue;
                } else if (tag.contains("AHAL_StreamOutDpin:")) {
                    if (tag.endsWith("start: out")) key="start";
                    else if (tag.endsWith("stop: out")) key="stop";
                    else if (tag.contains("setConnState:")) key="link";
                    else continue;
                } else continue;
                stamps.add(fields[0]);timeline.add(key);
            }
        }
        boolean ends(String first,String last) {
            int n=timeline.size();
            return n>=2 && first.equals(timeline.get(n-2)) && last.equals(timeline.get(n-1));
        }
        String live() {
            return ends("mute","start") ? stamps.get(stamps.size()-1) : "";
        }
        long at(int i) {
            return Math.round(1000 * Double.parseDouble(stamps.get(i)));
        }
        boolean agreesWithStart(Route route) {
            int n = timeline.size();
            // Older transitions can roll out of the main log. Require the
            // current connection and playback command in AudioFlinger too.
            return route.playing && (n==0 || (timeline.get(n-1).equals("start") &&
                    Math.abs(at(n-1)-route.command)<1500));
        }
        boolean freshPause(long command) {
            int n = timeline.size();
            if (n>0 && timeline.get(n-1).equals("open")) --n;
            return n>=2 && timeline.get(n-2).equals("release") && timeline.get(n-1).equals("stop") &&
                Math.abs(at(n-2)-command)<100 && at(n-1)>=at(n-2) && at(n-1)-command<1000;
        }
        boolean stillPaused(long command) {
            int n=timeline.size();
            if (n==0) return true; // caller also verifies the exact owned pause in AudioFlinger
            if (freshPause(command)) return true;
            if (timeline.get(n-1).equals("open")) --n;
            return n==0 || (n==1 && timeline.get(0).equals("stop") && Math.abs(at(0)-command)<1000);
        }
    }

    // AudioFlinger groups these records by caller, so their display order
    // alone does not identify the latest command. Retain the connection,
    // the DP service PID, and the exact timestamp of our own mute operation.
    static final class Route {
        private static final DateTimeFormatter FORMAT =
            DateTimeFormatter.ofPattern("uuuu-MM-dd HH:mm:ss.SSS",Locale.ROOT)
                             .withResolverStyle(java.time.format.ResolverStyle.STRICT);
        final int pid, owner;
        final long connection, command;
        final boolean playing;
        final int writer;
        private Route(int pid,int owner,long link,long command,boolean playing,int writer) {
            this.pid=pid;this.owner=owner;this.connection=link;this.command=command;
            this.playing=playing;this.writer=writer;
        }
        boolean sameSession(Route other) {
            return other!=null && connection==other.connection && pid==other.pid && owner==other.owner;
        }
        boolean ownPause(Route before,long earliest,long latest) {
            return sameSession(before) && before.playing && !playing && writer==2000 &&
                command>before.command && command>=earliest && command<=latest;
        }
        boolean stillOwns(Route other) {
            return sameSession(other) && !playing && writer==2000 && !other.playing &&
                    other.writer==writer && command==other.command;
        }
        static Route parse(String history, long now, ZoneId zone) {
            try {
                String[] lines=history.split("\n");
                int pid=Integer.parseInt(lines[0]), owner=Integer.parseInt(lines[1]);
                if (pid<=0 || owner<10000) return null;
                int year=Instant.ofEpochMilli(now).atZone(zone).getYear();
                long link=0, command=0;
                boolean connected=false,playing=false;
                int writer=0,connector=0;
                for (int i=2;i<lines.length;i++) {
                    String[] row=lines[i].trim().split(" +");
                    if (row.length!=4 || !row[2].matches("[0-9]+,")) return null;
                    String when="-"+row[0]+" "+row[1];
                    LocalDateTime local=LocalDateTime.parse(year+when,FORMAT);
                    if (local.atZone(zone).toInstant().toEpochMilli()>now+86400000L)
                        local=LocalDateTime.parse((year-1)+when,FORMAT);
                    if (zone.getRules().getValidOffsets(local).size()!=1) return null;
                    long stamp=local.atZone(zone).toInstant().toEpochMilli();
                    if (stamp>now+100) return null;
                    int uid=Integer.parseInt(row[2].substring(0,row[2].length()-1));
                    if (row[3].matches("AUDIO_DPIN_CONN_STATE=(on|off)")) {
                        if (stamp==link) return null;
                        if (stamp<link) continue;
                        link=stamp; connected=row[3].endsWith("=on"); connector=uid;
                    } else if (row[3].matches("AUDIO_DPIN_STATE=(on|off)")) {
                        if (stamp==command) return null;
                        if (stamp<command) continue;
                        command=stamp; playing=row[3].endsWith("=on"); writer=uid;
                    } else return null;
                }
                if (!connected || link==0 || connector!=owner || command<=link ||
                    (writer!=owner && writer!=2000)) return null;
                return new Route(pid,owner,link,command,playing,writer);
            } catch (RuntimeException e) { return null; }
        }
    }

    static void marker(byte[] data,int tick) {
        // Four short, low-level 1 kHz alignment marks. No microphone is opened.
        for(int i=0;i<480;i++) {
            double t=(tick%100)*480+i;
            int value=t>=9600 ? 0 : (int)Math.round(600*Math.sin(2*Math.PI*t/48)*
                Math.min(1,Math.min(t,9600-t)/240));
            data[2*i]=(byte)value;data[2*i+1]=(byte)(value>>8);
        }
    }
}
