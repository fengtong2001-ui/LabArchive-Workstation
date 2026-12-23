import ij.*;
import ij.gui.*;
import ij.io.Opener;
import ij.plugin.ChannelSplitter;
import ij.plugin.filter.BackgroundSubtracter;
import ij.process.*;
import ij.measure.Measurements;
import java.io.*;
import java.nio.*;
import java.util.*;
import javax.imageio.ImageIO;

/** Single-threaded. Cached planes never receive destructive operations. */
public class ImageJHelperV2 extends ImageJHelper implements Measurements {
    static final Map<String,ImagePlus> cache = new LinkedHashMap<>(16,.75f,true) {
        protected boolean removeEldestEntry(Map.Entry<String,ImagePlus> e) { return size()>12; }
    };

    static ImageProcessor source(Map<String,Object> p) throws Exception {
        String key=reqString(p,"key");
        if(cache.containsKey(key)) return cache.get(key).getProcessor();
        ImageProcessor ip;
        if(p.containsKey("path")) {
            Opener opener=new Opener();
            opener.setSilentMode(true);
            opener.doNotUseBioFormats();
            ImagePlus imp=opener.openImage(reqString(p,"path"));
            if(imp==null) throw new IOException();
            ip=imp.getProcessor();
            String c=optString(p,"channel","gray");
            if(ip instanceof ColorProcessor rgb) {
                if(c.equals("gray")) {
                    rgb.setRGBWeights(.2126,.7152,.0722);
                    ip=rgb.convertToByte(false);
                } else ip=ChannelSplitter.split(imp)["rgb".indexOf(c)].getProcessor();
            } else if(imp.getNChannels()>1 && !c.equals("gray"))
                ip=ChannelSplitter.split(imp)["rgb".indexOf(c)].getProcessor();
        } else {
            if(!p.containsKey("data")) return null;
            int w=reqInt(p,"w"),h=reqInt(p,"h");
            byte[] raw=Base64.getDecoder().decode(reqString(p,"data"));
            if(raw.length==w*h) ip=new ByteProcessor(w,h,raw);
            else {
                short[] a=new short[w*h];
                ByteBuffer.wrap(raw).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().get(a);
                ip=new ShortProcessor(w,h,a,null);
            }
        }
        if(ip.getBitDepth()!=8 && ip.getBitDepth()!=16) throw new IOException("depth");
        cache.put(key,new ImagePlus("plane",ip));
        return ip;
    }

    static ImageProcessor rotate(ImageProcessor in,double deg,double pad) {
        if(deg==0) return in;
        if(deg%90==0) {
            ImageProcessor out=in;
            for(int i=0;i<((int)(deg/90)%4+4)%4;i++) out=out.rotateRight();
            return out;
        }
        double c=Math.abs(Math.cos(Math.toRadians(deg))),s=Math.abs(Math.sin(Math.toRadians(deg)));
        int w=in.getWidth(),h=in.getHeight();
        int W=(int)Math.ceil(w*c+h*s),H=(int)Math.ceil(h*c+w*s);
        W+=(W-w)&1; H+=(H-h)&1;
        ImageProcessor out=in.createProcessor(W,H);
        out.setValue(pad); out.fill(); out.insert(in,(W-w)/2,(H-h)/2);
        out.setBackgroundValue(pad);
        out.setInterpolationMethod(ImageProcessor.BILINEAR);
        out.rotate(deg);
        return out;
    }

    static String png(ImageProcessor ip) throws IOException {
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        ImageIO.write(ip.getBufferedImage(),"png",out);
        return Base64.getEncoder().encodeToString(out.toByteArray());
    }

    static ImageStatistics stats(ImageProcessor ip,Roi roi,int flags) {
        ip.setRoi(roi);
        try { return ImageStatistics.getStatistics(ip,flags,null); }
        finally { ip.resetRoi(); }
    }

    static Object boxes(ImageProcessor ip,Map<String,Object> p) throws Exception {
        List<Object> rows=new ArrayList<>();
        int d=reqInt(p,"band"), limit=ip.getBitDepth()==16?65535:255;
        for(Object item:(List<?>)p.get("boxes")) {
            Roi roi=buildRoi(Map.of("roi",item),ip.getWidth(),ip.getHeight());
            var b=roi.getBounds();
            int top=Math.min(d,b.y),bottom=Math.min(d,ip.getHeight()-b.y-b.height);
            ImageStatistics a=stats(ip,roi,AREA|MEAN|MIN_MAX);
            ip.setThreshold(reqInt(p,"sat"),reqInt(p,"sat"),ImageProcessor.NO_LUT_UPDATE);
            int sat;
            try { sat=stats(ip,roi,AREA|LIMIT).pixelCount; } finally { ip.resetThreshold(); }
            double bg=reqInt(p,"sat")==0?limit:0;
            if(top+bottom>0) {
                ImageProcessor ring=ip.createProcessor(b.width,top+bottom);
                if(top>0) ring.insert(crop(ip,new Roi(b.x,b.y-top,b.width,top)),0,0);
                if(bottom>0) ring.insert(crop(ip,new Roi(b.x,b.y+b.height,b.width,bottom)),0,top);
                ImageStatistics r=ImageStatistics.getStatistics(ring,MEAN|MEDIAN,null);
                bg=Boolean.TRUE.equals(p.get("median"))?r.median:r.mean;
            }
            rows.add(List.of(a.mean*a.pixelCount,a.min,a.max,sat,bg));
        }
        return rows;
    }

    static ImageProcessor crop(ImageProcessor ip,Roi roi) {
        ip.setRoi(roi);
        try { return ip.crop(); } finally { ip.resetRoi(); }
    }

    static Object run(Map<String,Object> p) throws Exception {
        String op=reqString(p,"op");
        if(op.equals("version")) return IJ.getVersion();
        ImageProcessor src=source(p);
        if(src==null) return "miss";
        ImageProcessor ip=rotate(src,optNumber(p,"angle",0),optNumber(p,"pad",255));
        int w=ip.getWidth(),h=ip.getHeight();
        Roi roi=p.containsKey("roi")?buildRoi(p,w,h):new Roi(0,0,w,h);
        switch(op) {
            case "size": return List.of(w,h,ip.getBitDepth());
            case "measure": {
                List<Object> results=new ArrayList<>();
                for(Object item:(List<?>)p.get("boxes")) {
                    Roi r=buildRoi(Map.of("roi",item),w,h);
                    ImageStatistics a=stats(ip,r,AREA|MEAN|MIN_MAX);
                    results.add(Map.of("areaPx",a.pixelCount,"mean",a.mean,"rawIntDen",a.mean*a.pixelCount));
                }
                return results;
            }
            case "boxes": return boxes(ip,p);
            case "limit": {
                double lo;
                if(p.get("low")==null) {
                    ip.setRoi(roi);
                    try { lo=new AutoThresholder().getThreshold("Otsu",ip.getHistogram())+1; }
                    finally { ip.resetRoi(); }
                } else lo=reqNumber(p,"low");
                double hi=reqNumber(p,"high");
                if(lo>hi) throw new IllegalArgumentException();
                ip.setThreshold(lo,hi,ImageProcessor.NO_LUT_UPDATE);
                try {
                    ImageStatistics a=stats(ip,roi,AREA|MEAN|LIMIT);
                    return Map.of("insideCount",a.pixelCount,"insideMean",a.pixelCount==0?0:a.mean,"low",lo,"high",hi);
                } finally { ip.resetThreshold(); }
            }
            case "profile": {
                ImageProcessor part=crop(ip,roi);
                double radius=optNumber(p,"radius",0);
                if(radius>0) new BackgroundSubtracter().rollingBallBackground(part,radius,false,Boolean.TRUE.equals(p.get("dark")),false,true,true);
                ImagePlus imp=new ImagePlus("profile",part);
                imp.setRoi(0,0,part.getWidth(),part.getHeight());
                return Arrays.stream(new ProfilePlot(imp,"y".equals(p.get("axis"))).getProfile()).boxed().toList();
            }
            case "membrane": {
                int x=Math.max(1,(int)(w*.06)),y=Math.max(1,(int)(h*.06));
                ShapeRoi border=new ShapeRoi(new Roi(0,0,w,h));
                border.not(new ShapeRoi(new Roi(x,y,w-2*x,h-2*y)));
                ImageStatistics b=stats(ip,border,MEDIAN|STD_DEV);
                double tolerance=Math.max(12,Math.min(60,b.stdDev*3.5+10));
                ImageProcessor part=crop(ip,roi);
                part.setThreshold(Math.max(0,b.median-tolerance),Math.min(255,b.median+tolerance),ImageProcessor.NO_LUT_UPDATE);
                ImageProcessor mask=part.createMask();
                mask.invert();
                ImagePlus imp=new ImagePlus("membrane",mask);
                imp.setRoi(0,0,mask.getWidth(),mask.getHeight());
                double[] profile=new ProfilePlot(imp,"y".equals(p.get("axis"))).getProfile();
                return List.of(b.median,Arrays.stream(profile).map(v->v/255).boxed().toList());
            }
            case "hist": {
                ip.setRoi(roi);
                try { return Arrays.stream(ip.getHistogram()).boxed().toList(); }
                finally { ip.resetRoi(); }
            }
            case "display": {
                ImageProcessor copy=crop(ip,roi);
                int mw=optInt(p,"mw",w),mh=optInt(p,"mh",h);
                double scale=Math.min(1,Math.min(mw/(double)copy.getWidth(),mh/(double)copy.getHeight()));
                if(scale<1) copy=copy.resize(Math.max(1,(int)Math.round(copy.getWidth()*scale)),Math.max(1,(int)Math.round(copy.getHeight()*scale)),true);
                return List.of(png(copy),copy.getWidth(),copy.getHeight());
            }
            case "native": {
                byte[] raw;
                if(ip.getBitDepth()==16) {
                    raw=new byte[w*h*2];
                    ByteBuffer.wrap(raw).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().put((short[])ip.getPixels());
                } else raw=(byte[])ip.getPixels();
                return List.of(w,h,ip.getBitDepth(),Base64.getEncoder().encodeToString(raw));
            }
            default: throw new IllegalArgumentException();
        }
    }
    public static void main(String[] args) throws Exception {
        PrintStream out=System.out;
        System.setOut(System.err);
        BufferedReader reader=new BufferedReader(new InputStreamReader(System.in,java.nio.charset.StandardCharsets.UTF_8));
        for(String line;(line=reader.readLine())!=null;) {
            try { out.println(MiniJson.stringify(run(params(MiniJson.parse(line))))); }
            catch(Throwable e) { out.println(MiniJson.stringify(Map.of("error",e.getClass().getSimpleName()))); }
        }
    }
}
