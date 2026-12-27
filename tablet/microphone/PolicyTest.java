import java.util.Arrays;
public final class PolicyTest {
    private static final String GOOD= "yingtian M367FC 37\n18.2.5.0.2611242004\nowner=170\ndisplay\n"+
        "- Actual mode = MODE_IN_CALL\n  - Pid: 170\n  - Package: com.milink.service\n  Recording active: false\n"+
        "  mic mute FromSwitch=false FromRestrictions=false FromApi=false from system=false\n"+
        "    mCallState=0\nempty\nport=14\n";
    private static void check(boolean value) {
        if (!value) throw new AssertionError();
    }
    static String line(int n, String msg) {
        return " 1798300612."+n+"1  12 13 I AHAL_"+msg+"\n";
    }
    private static SessionPolicy.Route route(String data) {
        return SessionPolicy.Route.parse(data,1798306300000L,java.time.ZoneId.of("Asia/Shanghai"));
    }
    static void rotation() {
        String link="11152\n10150\n12-27 00:43:37.559 10150, AUDIO_DPIN_CONN_STATE=on\n";
        String first="12-27 00:43:42.818 10150, AUDIO_DPIN_STATE=on\n";
        String play="12-27 00:45:47.137 2000, AUDIO_DPIN_STATE=on\n";
        String pause="12-27 00:47:26.882 2000, AUDIO_DPIN_STATE=off\n";
        String resumed="12-27 01:29:58.896 2000, AUDIO_DPIN_STATE=on\n";
        String events="1798303646.883 1 I AHAL_DpinMute: DPIN mute state will change to off after 100ms\n"+
            "1798303646.904 1 I AHAL_StreamOutDpin: stop: out\n"+
            "1798303647.574 1 I AHAL_DpinMute: DPIN mute state changed to off\n";
        SessionPolicy.Route before=route(link+play+first), current=route(link+pause+first+play);
        SessionPolicy.Events hw=new SessionPolicy.Events(events);
        check(before.playing && current.ownPause(before,1798303646870L,1798303646900L));
        check(!current.ownPause(before,1798303646883L,1798303646900L));
        check(hw.freshPause(current.command) && hw.stillPaused(current.command));
        check(!hw.freshPause(before.command));
        check(current.stillOwns(route(link+pause)));
        check(!current.stillOwns(route(link+resumed+pause)));
        check(!current.stillOwns(route(link+pause.replace("26.882","26.883"))));
        check(!current.stillOwns(route(link.replace("11152","11153")+pause)));
        check(!current.stillOwns(route(link.replace("37.559","37.560")+pause)));
        check(!current.stillOwns(route(link+pause.replace("2000","10150"))));
        check(!current.stillOwns(route(link+pause.replace("2000","10003"))));
        check(!current.stillOwns(route(link+pause+"12-27 00:48:37.559 10150, AUDIO_DPIN_CONN_STATE=off\n")));
        check(route(link+pause+"ambiguous")==null && route("")==null && route(link+pause+pause)==null);
        SessionPolicy.Events rolled=new SessionPolicy.Events("");
        check(!rolled.freshPause(current.command));
        check(rolled.stillPaused(current.command) && rolled.agreesWithStart(before));
        check(!rolled.agreesWithStart(current));
        SessionPolicy.Events restart=new SessionPolicy.Events(events+
            "1798306198.897 1 I AHAL_DpinMute: DPIN mute state changed to on\n"+
            "1798306199.000 1 I AHAL_StreamOutDpin: start: out\n");
        check(!restart.stillPaused(current.command));
        check(restart.agreesWithStart(route(link+resumed)));
        check(!restart.agreesWithStart(before));
        check(SessionPolicy.Route.parse("100\n10076\n12-31 23:56:10.333 10076, AUDIO_DPIN_CONN_STATE=on\n"+
            "01-01 00:00:08.822 10076, AUDIO_DPIN_STATE=on", java.time.Instant.parse("2027-01-01T00:03:00Z").toEpochMilli(),
            java.time.ZoneOffset.UTC).playing);
    }
    public static void main(String[] args) {
        rotation();
        check(SessionPolicy.check(GOOD)==14);
        for (String part:GOOD.split("\n")) check(SessionPolicy.check(GOOD.replace(part+"\n",""))==0);
        for (String name:new String[]{"Switch","Restrictions","Api","system"})
            check(SessionPolicy.check(GOOD.replace(name+"=false",name+"=true"))==0);
        for (String more:new String[]{"mCallState=1","mCallState=2","port=5","busy","port=0","port=nan"})
            check(SessionPolicy.check(GOOD+more)==0);
        check(SessionPolicy.check(GOOD.replace("Pid: 170","Pid: 100"))==0);
        check(SessionPolicy.check(GOOD.replace("com.milink.service","com.example"))==0);
        check(SessionPolicy.check(GOOD.replace("MODE_IN_CALL","MODE_NORMAL"))==0);
        String on=line(11,"DpinMute: setState: DPIN mute state changed to on")+
            line(12,"StreamOutDpin: start: out");
        String releasing=line(13,"DpinMute: setState: DPIN mute state will change to off after 100ms");
        String paused=on+releasing+line(14,"StreamOutDpin: stop: out");
        String open=paused+line(15,"DpinMute: isMuted: DPIN mute state changed to off");
        String previous=new SessionPolicy.Events(on).live();
        check(previous.equals("1798300612.121"));
        long command=1798300612131L;
        check(new SessionPolicy.Events(paused).freshPause(command));
        check(new SessionPolicy.Events(open).stillPaused(command));
        check(!new SessionPolicy.Events(open+on).stillPaused(command));
        check(!new SessionPolicy.Events(open+line(16,"StreamOutDpin: setConnState: c:1 n:0")).stillPaused(command));
        check(!new SessionPolicy.Events(paused).freshPause(command-1000));
        check(!new SessionPolicy.Events(on+releasing).freshPause(command));
        check(new SessionPolicy.Events("").live().isEmpty());
        byte[] b=new byte[960],empty=new byte[960];
        for (int tick=0;tick<400;tick++) {
            SessionPolicy.marker(b,tick);
            check(Arrays.equals(b,empty)==(tick%100>=20));
            for(int i=0;i<b.length;i+=2) check(Math.abs((b[i+1]<<8)|(b[i]&255))<=600);
        }
        System.out.println("DP playback, log rotation, changed ownership, privacy, calls, input port and four test marks OK");
    }
}
