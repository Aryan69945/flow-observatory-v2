import cic.cs.unb.ca.jnetpcap.*;
import java.io.*;
import java.lang.reflect.Field;
import java.net.InetAddress;
import java.util.Map;
import org.jnetpcap.PcapClosedException;

public class HistoricalProbe {
    public static void main(String[] args) throws Exception {
        FlowGenerator generator = new FlowGenerator(true,120000000L,5000000L);
        PacketReader reader = new PacketReader(args[0]);
        int consumed=0, decoded=0;
        try {
            while(true) {
                BasicPacketInfo packet=reader.nextPacket();
                consumed++;
                if(packet!=null) { decoded++; generator.addPacket(packet); }
            }
        } catch(PcapClosedException end) {}
        generator.dumpFlowBasedFeatures(args[1]+File.separator,"historical_raw.csv","upstream dumpFlowBasedFeaturesEx column order");
        try(PrintWriter out=new PrintWriter(new File(args[1],"historical.csv"))) {
            out.println("src,sport,dst,dport,protocol,start_us,end_us,duration,forward,backward,forward_bytes,backward_bytes,syn,ack,fin_indicator,rst_indicator,state");
            for(String name:new String[]{"finishedFlows","currentFlows"}) {
                Field field=FlowGenerator.class.getDeclaredField(name);
                field.setAccessible(true);
                for(Object value:((Map<?,?>)field.get(generator)).values()){
                    BasicFlow f=(BasicFlow)value;
                    if(f.packetCount()<=1) continue; // upstream CSV emission criterion
                    out.printf("%s,%d,%s,%d,%d,%d,%d,%d,%d,%d,%.0f,%.0f,%d,%d,%d,%d,%s%n",
                      InetAddress.getByAddress(f.getSrc()).getHostAddress(),f.getSrcPort(),
                      InetAddress.getByAddress(f.getDst()).getHostAddress(),f.getDstPort(),f.getProtocol(),
                      f.getFlowStartTime(),f.getFlowStartTime()+f.getFlowDuration(),f.getFlowDuration(),
                      f.getTotalFwdPackets(),f.getTotalBackwardPackets(),f.getTotalLengthofFwdPackets(),f.getTotalLengthofBwdPackets(),
                      f.getFlagCount("SYN"),f.getFlagCount("ACK"),f.getFlagCount("FIN"),f.getFlagCount("RST"),name);
                }
                System.out.println(name+" "+((Map<?,?>)field.get(generator)).size());
            }
        }
        System.out.println("pcap records "+consumed+" decoded "+decoded);
    }
}
