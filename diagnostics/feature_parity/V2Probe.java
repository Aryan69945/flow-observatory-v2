import iscx.cs.unb.ca.ifm.flowgen.FlowGenerator;
import iscx.cs.unb.ca.ifm.reader.PacketReader;
import iscx.cs.unb.ca.ifm.data.*;
import java.io.*;
import java.lang.reflect.Field;
import java.util.Map;
import org.jnetpcap.PcapClosedException;

public class V2Probe {
    public static void main(String[] args) throws Exception {
        FlowGenerator g=new FlowGenerator(true,120000000L,5000000L);
        PacketReader reader=new PacketReader(args[0]);
        int seen=0, decoded=0;
        try {
            while(true){
                BasicPacketInfo p=reader.nextPacket(); seen++;
                if(p!=null){ decoded++; g.addPacket(p); }
            }
        } catch(PcapClosedException eof){}
        g.dumpFlowBasedFeatures(args[1]+File.separator,"v2_raw.csv");
        try(PrintWriter w=new PrintWriter(new File(args[1],"v2_boundaries.csv"))){
            w.println("start_us,end_us,state,wire_csv");
            for(String name:new String[]{"finishedFlows","currentFlows"}){
                Field field=FlowGenerator.class.getDeclaredField(name);
                field.setAccessible(true);
                Map<?,?> flows=(Map<?,?>)field.get(g);
                System.out.println(name+" "+flows.size());
                for(Object v:flows.values()){
                    BasicFlow f=(BasicFlow)v;
                    Field flags=BasicFlow.class.getDeclaredField("flagCounts"); flags.setAccessible(true);
                    System.out.println("emission order "+((Map<?,?>)flags.get(f)).keySet());
                    if(f.getForward().size()+f.getBackward().size()>1)
                        w.println(f.getFlowStartTime()+","+f.getLastSeen()+","+name+",\""+f.dumpFlowBasedFeatures()+"\"");
                }
            }
        }
        System.out.println("records "+seen+" decoded "+decoded);
    }
}

