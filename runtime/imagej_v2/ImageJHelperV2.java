import ij.*;
import ij.gui.*;
import ij.io.Opener;
import ij.plugin.filter.BackgroundSubtracter;
import ij.plugin.filter.EDM;
import ij.plugin.filter.ParticleAnalyzer;
import ij.plugin.filter.RankFilters;
import ij.process.*;
import ij.measure.Measurements;
import ij.measure.ResultsTable;
import java.awt.Rectangle;
import java.awt.image.BufferedImage;
import java.io.*;
import java.nio.*;
import java.util.*;
import javax.imageio.ImageIO;

/** Single-threaded. Cached planes never receive destructive operations. */
public class ImageJHelperV2 extends ImageJHelper implements Measurements {
    static final int MAX_CACHE_ENTRIES = 4;
    static final long MAX_CACHE_BYTES = 64L * 1024L * 1024L;
    static final long NATIVE_TEMP_FILE_PIXEL_THRESHOLD = 500_000L;

    static final LinkedHashMap<String, ImagePlus> cache = new LinkedHashMap<>(8, .75f, true);
    static final LinkedHashMap<String, double[]> floatRangeCache = new LinkedHashMap<>(8, .75f, true);
    static long cacheBytes = 0L;

    static long planeBytes(ImageProcessor ip) {
        if (ip == null) return 0L;
        return (long) ip.getWidth() * (long) ip.getHeight() * (ip.getBitDepth() == 16 ? 2L : 1L);
    }

    static void clearCache() {
        cache.clear();
        floatRangeCache.clear();
        cacheBytes = 0L;
    }

    static void evictCacheFor(long incomingBytes) {
        Iterator<Map.Entry<String, ImagePlus>> it = cache.entrySet().iterator();
        while (it.hasNext() && (cache.size() >= MAX_CACHE_ENTRIES || cacheBytes + incomingBytes > MAX_CACHE_BYTES)) {
            Map.Entry<String, ImagePlus> eldest = it.next();
            ImagePlus oldImp = eldest.getValue();
            if (oldImp != null) cacheBytes = Math.max(0L, cacheBytes - planeBytes(oldImp.getProcessor()));
            floatRangeCache.remove(eldest.getKey());
            it.remove();
        }
    }

    static void putCache(String key, ImageProcessor ip) {
        long bytes = planeBytes(ip);
        ImagePlus existing = cache.remove(key);
        if (existing != null) cacheBytes = Math.max(0L, cacheBytes - planeBytes(existing.getProcessor()));
        evictCacheFor(bytes);
        if (bytes <= MAX_CACHE_BYTES) {
            cache.put(key, new ImagePlus("plane", ip));
            cacheBytes += bytes;
        }
    }

    static ImagePlus openImageRobust(String path) throws IOException {
        Opener opener = new Opener();
        opener.setSilentMode(true);
        opener.doNotUseBioFormats();
        ImagePlus imp = opener.openImage(path);
        if (imp == null) {
            File f = new File(path);
            if (f.isFile()) {
                BufferedImage bi = ImageIO.read(f);
                if (bi != null) imp = new ImagePlus("io", bi);
            }
        }
        if (imp == null) {
            throw new IOException("Unable to decode image: " + new File(path).getName());
        }
        return imp;
    }

    static ImageProcessor source(Map<String, Object> p) throws Exception {
        String key = reqString(p, "key");
        ImagePlus cached = cache.get(key);
        if (cached != null) return cached.getProcessor();
        ImageProcessor ip;
        if (p.containsKey("path")) {
            ImagePlus imp = openImageRobust(reqString(p, "path"));
            ip = imp.getProcessor();
            String c = optString(p, "channel", "gray");
            if (ip instanceof ColorProcessor rgb) {
                if (c.equals("gray")) {
                    rgb.setRGBWeights(.2126, .7152, .0722);
                    ip = rgb.convertToByte(false);
                } else {
                    int idx = "rgb".indexOf(c);
                    int chNum = idx >= 0 ? (idx + 1) : 1;
                    ip = rgb.getChannel(chNum, null);
                }
            } else if (imp.getNChannels() > 1 && !c.equals("gray")) {
                int idx = "rgb".indexOf(c);
                int nCh = imp.getNChannels();
                int chNum = idx >= 0 ? Math.min(idx + 1, nCh) : 1;
                int stackIdx = imp.getStackIndex(chNum, 1, 1);
                ip = imp.getStack().getProcessor(stackIdx);
            }
            if (ip instanceof FloatProcessor || ip.getBitDepth() == 32) {
                ip.resetMinAndMax();
                double fMin = ip.getMin();
                double fMax = ip.getMax();
                floatRangeCache.put(key, new double[]{fMin, fMax});
                ip = ip.convertToShort(true);
            } else {
                floatRangeCache.remove(key);
            }
            imp = null;
        } else {
            if (!p.containsKey("data")) return null;
            int w = reqInt(p, "w"), h = reqInt(p, "h");
            byte[] raw = Base64.getDecoder().decode(reqString(p, "data"));
            if (raw.length == w * h) ip = new ByteProcessor(w, h, raw);
            else {
                short[] a = new short[w * h];
                ByteBuffer.wrap(raw).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().get(a);
                ip = new ShortProcessor(w, h, a, null);
            }
        }
        if (ip.getBitDepth() != 8 && ip.getBitDepth() != 16) {
            throw new IOException("Unsupported bit depth: " + ip.getBitDepth());
        }
        putCache(key, ip);
        return ip;
    }

    static ImageProcessor rotate(ImageProcessor in, double deg, double pad) {
        if (deg == 0) return in;
        if (deg % 90 == 0) {
            ImageProcessor out = in;
            for (int i = 0; i < ((int) (deg / 90) % 4 + 4) % 4; i++) out = out.rotateRight();
            return out;
        }
        double c = Math.abs(Math.cos(Math.toRadians(deg))), s = Math.abs(Math.sin(Math.toRadians(deg)));
        int w = in.getWidth(), h = in.getHeight();
        int W = (int) Math.ceil(w * c + h * s), H = (int) Math.ceil(h * c + w * s);
        W += (W - w) & 1;
        H += (H - h) & 1;
        ImageProcessor out = in.createProcessor(W, H);
        out.setValue(pad);
        out.fill();
        out.insert(in, (W - w) / 2, (H - h) / 2);
        out.setBackgroundValue(pad);
        out.setInterpolationMethod(ImageProcessor.BILINEAR);
        out.rotate(deg);
        return out;
    }

    static String png(ImageProcessor ip) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        ImageIO.write(ip.getBufferedImage(), "png", out);
        return Base64.getEncoder().encodeToString(out.toByteArray());
    }

    static ImageStatistics stats(ImageProcessor ip, Roi roi, int flags) {
        ip.setRoi(roi);
        try {
            return ImageStatistics.getStatistics(ip, flags, null);
        } finally {
            ip.resetRoi();
        }
    }

    static Object boxes(ImageProcessor ip, Map<String, Object> p) throws Exception {
        List<Object> rows = new ArrayList<>();
        int d = reqInt(p, "band"), limit = ip.getBitDepth() == 16 ? 65535 : 255;
        double radius = optNumber(p, "radius", 0);
        boolean lightBg = reqInt(p, "sat") == 0;
        ImageProcessor measIp = ip;
        if (radius > 0) {
            measIp = ip.duplicate();
            new BackgroundSubtracter().rollingBallBackground(measIp, radius, false, lightBg, false, true, true);
        }
        for (Object item : (List<?>) p.get("boxes")) {
            Roi roi = buildRoi(Map.of("roi", item), ip.getWidth(), ip.getHeight());
            var b = roi.getBounds();
            int top = Math.min(d, b.y), bottom = Math.min(d, ip.getHeight() - b.y - b.height);
            ImageStatistics a = stats(measIp, roi, AREA | MEAN | MIN_MAX);
            ip.setThreshold(reqInt(p, "sat"), reqInt(p, "sat"), ImageProcessor.NO_LUT_UPDATE);
            int sat;
            try {
                sat = stats(ip, roi, AREA | LIMIT).pixelCount;
            } finally {
                ip.resetThreshold();
            }
            double bg = lightBg ? limit : 0;
            if (radius <= 0 && top + bottom > 0) {
                ImageProcessor ring = ip.createProcessor(b.width, top + bottom);
                if (top > 0) ring.insert(crop(ip, new Roi(b.x, b.y - top, b.width, top)), 0, 0);
                if (bottom > 0) ring.insert(crop(ip, new Roi(b.x, b.y + b.height, b.width, bottom)), 0, top);
                ImageStatistics r = ImageStatistics.getStatistics(ring, MEAN | MEDIAN, null);
                bg = Boolean.TRUE.equals(p.get("median")) ? r.median : r.mean;
            }
            rows.add(List.of(a.mean * a.pixelCount, a.min, a.max, sat, bg));
        }
        return rows;
    }

    static ImageProcessor crop(ImageProcessor ip, Roi roi) {
        ip.setRoi(roi);
        try {
            return ip.crop();
        } finally {
            ip.resetRoi();
        }
    }

    static boolean optBool(Map<String, Object> p, String key, boolean dflt) {
        Object v = p.get(key);
        return v instanceof Boolean ? (Boolean) v : dflt;
    }

    static int numInt(Object v, int dflt) {
        return v instanceof Number ? (int) Math.round(((Number) v).doubleValue()) : dflt;
    }

    static Roi parseFlexibleRoi(Map<String, Object> p, int w, int h) throws Exception {
        Object rawRoi = p.get("roi");
        if (!(rawRoi instanceof Map)) return new Roi(0, 0, w, h);
        Map<String, Object> roi = params(rawRoi);
        String kind = optString(roi, "kind", "rectangle").toLowerCase();
        if ("polygon".equals(kind) || roi.containsKey("points") || (roi.containsKey("xpoints") && roi.containsKey("ypoints"))) {
            int[] xs, ys;
            if (roi.get("points") instanceof List<?> pts && pts.size() >= 3) {
                xs = new int[pts.size()];
                ys = new int[pts.size()];
                for (int i = 0; i < pts.size(); i++) {
                    Object pt = pts.get(i);
                    if (pt instanceof List<?> pair && pair.size() >= 2) {
                        xs[i] = Math.max(0, Math.min(w - 1, numInt(pair.get(0), 0)));
                        ys[i] = Math.max(0, Math.min(h - 1, numInt(pair.get(1), 0)));
                    } else if (pt instanceof Map<?, ?> pm) {
                        xs[i] = Math.max(0, Math.min(w - 1, numInt(pm.get("x"), 0)));
                        ys[i] = Math.max(0, Math.min(h - 1, numInt(pm.get("y"), 0)));
                    } else throw new IllegalArgumentException("invalid polygon point");
                }
            } else {
                List<?> xList = (List<?>) roi.get("xpoints");
                List<?> yList = (List<?>) roi.get("ypoints");
                if (xList == null || yList == null || xList.size() != yList.size() || xList.size() < 3)
                    throw new IllegalArgumentException("invalid polygon roi");
                xs = new int[xList.size()];
                ys = new int[yList.size()];
                for (int i = 0; i < xList.size(); i++) {
                    xs[i] = Math.max(0, Math.min(w - 1, numInt(xList.get(i), 0)));
                    ys[i] = Math.max(0, Math.min(h - 1, numInt(yList.get(i), 0)));
                }
            }
            return new PolygonRoi(xs, ys, xs.length, Roi.POLYGON);
        }
        int x = Math.max(0, Math.min(w - 1, numInt(roi.get("x"), 0)));
        int y = Math.max(0, Math.min(h - 1, numInt(roi.get("y"), 0)));
        int rw = Math.max(1, Math.min(w - x, numInt(roi.get("width"), w)));
        int rh = Math.max(1, Math.min(h - y, numInt(roi.get("height"), h)));
        if ("ellipse".equals(kind) || "oval".equals(kind)) return new OvalRoi(x, y, rw, rh);
        return new Roi(x, y, rw, rh);
    }

    static int[] parseRgbColor(String hex, int dr, int dg, int db) {
        if (hex != null) {
            String s = hex.trim();
            if (s.startsWith("#")) s = s.substring(1);
            if (s.length() == 6) {
                try {
                    return new int[] {
                        Integer.parseInt(s.substring(0, 2), 16),
                        Integer.parseInt(s.substring(2, 4), 16),
                        Integer.parseInt(s.substring(4, 6), 16)
                    };
                } catch (NumberFormatException ignored) {}
            }
        }
        return new int[] {dr, dg, db};
    }

    static double[] resolveThresholdRange(ImageProcessor ip, Roi roi, Map<String, Object> p, double maxVal) {
        boolean autoOtsu = optBool(p, "autoOtsu", false) || (p.get("low") == null && p.get("minThreshold") == null);
        double lo, hi;
        if (autoOtsu) {
            ip.setRoi(roi);
            int[] hist;
            ImageStatistics st;
            try {
                hist = ip.getHistogram();
                st = ImageStatistics.getStatistics(ip, MEDIAN, null);
            } finally {
                ip.resetRoi();
            }
            int t = new AutoThresholder().getThreshold("Otsu", hist);
            Object darkOpt = p.get("darkObjects");
            boolean isDark;
            if (darkOpt instanceof Boolean b) isDark = b;
            else if (darkOpt instanceof String s) {
                if ("true".equalsIgnoreCase(s)) isDark = true;
                else if ("false".equalsIgnoreCase(s)) isDark = false;
                else if ("auto".equalsIgnoreCase(s)) isDark = st.median > (maxVal * 0.5);
                else isDark = false;
            } else isDark = false;
            if (isDark) {
                lo = 0;
                hi = Math.max(0, Math.min(maxVal, t));
            } else {
                lo = Math.max(0, Math.min(maxVal, t + 1));
                hi = maxVal;
            }
        } else {
            lo = p.get("low") != null ? optNumber(p, "low", 0) : optNumber(p, "minThreshold", 0);
            hi = p.get("high") != null ? optNumber(p, "high", maxVal) : optNumber(p, "maxThreshold", maxVal);
        }
        if (lo > hi) throw new IllegalArgumentException("low > high");
        return new double[] {lo, hi, autoOtsu ? 1.0 : 0.0};
    }

    static String encodeSubMaskPng(ByteProcessor bp, int fullW, int fullH, int x0, int y0,
                                   int[] rgb, int alpha, int maxWidth) throws IOException {
        int outW = maxWidth > 0 && fullW > maxWidth ? maxWidth : fullW;
        int outH = outW == fullW ? fullH : Math.max(1, (int) Math.round(fullH * (outW / (double) fullW)));
        int a = Math.max(0, Math.min(255, alpha));
        int argb = (a << 24) | (rgb[0] << 16) | (rgb[1] << 8) | rgb[2];
        int bpW = bp.getWidth(), bpH = bp.getHeight();
        byte[] bpBytes = (byte[]) bp.getPixels();
        BufferedImage img = new BufferedImage(outW, outH, BufferedImage.TYPE_INT_ARGB);
        int[] line = new int[outW];
        for (int oy = 0; oy < outH; oy++) {
            int sy = outH == fullH ? oy : Math.min(fullH - 1, (int) (oy * (fullH / (double) outH)));
            int ly = sy - y0;
            if (ly < 0 || ly >= bpH) {
                Arrays.fill(line, 0);
            } else {
                int bpRow = ly * bpW;
                for (int ox = 0; ox < outW; ox++) {
                    int sx = outW == fullW ? ox : Math.min(fullW - 1, (int) (ox * (fullW / (double) outW)));
                    int lx = sx - x0;
                    line[ox] = (lx >= 0 && lx < bpW && (bpBytes[bpRow + lx] & 0xff) > 0) ? argb : 0;
                }
            }
            img.setRGB(0, oy, outW, 1, line, 0, outW);
        }
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        ImageIO.write(img, "png", out);
        return "data:image/png;base64," + Base64.getEncoder().encodeToString(out.toByteArray());
    }

    static String encodeDirectThresholdMaskPng(ImageProcessor ip, boolean hasSubRoi, Roi roi,
                                               double lo, double hi, int[] rgb, int alpha, int maxWidth) throws IOException {
        int w = ip.getWidth(), h = ip.getHeight();
        int outW = maxWidth > 0 && w > maxWidth ? maxWidth : w;
        int outH = outW == w ? h : Math.max(1, (int) Math.round(h * (outW / (double) w)));
        int a = Math.max(0, Math.min(255, alpha));
        int argb = (a << 24) | (rgb[0] << 16) | (rgb[1] << 8) | rgb[2];
        boolean is16 = ip.getBitDepth() == 16;
        short[] src16 = is16 ? (short[]) ip.getPixels() : null;
        byte[] src8 = is16 ? null : (byte[]) ip.getPixels();
        Rectangle rb = hasSubRoi ? roi.getBounds() : null;
        ImageProcessor roiMask = hasSubRoi ? roi.getMask() : null;
        byte[] roiMaskBytes = (roiMask instanceof ByteProcessor) ? (byte[]) roiMask.getPixels() : null;
        int roiMaskW = roiMask != null ? roiMask.getWidth() : 0;
        int rx0 = hasSubRoi ? Math.max(0, rb.x) : 0;
        int ry0 = hasSubRoi ? Math.max(0, rb.y) : 0;
        int rx1 = hasSubRoi ? Math.min(w, rb.x + rb.width) : w;
        int ry1 = hasSubRoi ? Math.min(h, rb.y + rb.height) : h;

        BufferedImage img = new BufferedImage(outW, outH, BufferedImage.TYPE_INT_ARGB);
        int[] line = new int[outW];
        for (int oy = 0; oy < outH; oy++) {
            int sy = outH == h ? oy : Math.min(h - 1, (int) (oy * (h / (double) outH)));
            if (sy < ry0 || sy >= ry1) {
                Arrays.fill(line, 0);
            } else {
                int srcRow = sy * w;
                int mRow = hasSubRoi && roiMask != null ? (sy - rb.y) * roiMaskW : 0;
                for (int ox = 0; ox < outW; ox++) {
                    int sx = outW == w ? ox : Math.min(w - 1, (int) (ox * (w / (double) outW)));
                    if (sx < rx0 || sx >= rx1) {
                        line[ox] = 0;
                        continue;
                    }
                    if (roiMask != null) {
                        int mv = roiMaskBytes != null
                            ? (roiMaskBytes[mRow + (sx - rb.x)] & 0xff)
                            : roiMask.get(sx - rb.x, sy - rb.y);
                        if (mv == 0) {
                            line[ox] = 0;
                            continue;
                        }
                    }
                    int v = is16 ? (src16[srcRow + sx] & 0xffff) : (src8[srcRow + sx] & 0xff);
                    line[ox] = (v >= lo && v <= hi) ? argb : 0;
                }
            }
            img.setRGB(0, oy, outW, 1, line, 0, outW);
        }
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        ImageIO.write(img, "png", out);
        return "data:image/png;base64," + Base64.getEncoder().encodeToString(out.toByteArray());
    }

    static Map<String, Object> particlesV2(ImageProcessor ip, Map<String, Object> p) throws Exception {
        int w = ip.getWidth(), h = ip.getHeight();
        boolean is16 = ip.getBitDepth() == 16;
        double maxVal = is16 ? 65535.0 : 255.0;
        boolean hasSubRoi = p.get("roi") instanceof Map;
        Roi roi = hasSubRoi ? parseFlexibleRoi(p, w, h) : new Roi(0, 0, w, h);
        double[] thr = resolveThresholdRange(ip, roi, p, maxVal);
        double lo = thr[0], hi = thr[1];
        boolean autoOtsu = thr[2] > 0.5;
        boolean watershed = optBool(p, "watershed", true);
        boolean excludeEdges = optBool(p, "excludeEdges", false);
        double minArea = p.get("minArea") != null ? optNumber(p, "minArea", 0.0) : optNumber(p, "minSize", 0.0);
        double maxArea = Double.POSITIVE_INFINITY;
        if (p.get("maxArea") instanceof Number n) maxArea = n.doubleValue();
        else if (p.get("maxSize") instanceof Number n) maxArea = n.doubleValue();
        double minCirc = Math.max(0.0, Math.min(1.0, optNumber(p, "minCircularity", 0.0)));
        double maxCirc = Math.max(minCirc, Math.min(1.0, optNumber(p, "maxCircularity", 1.0)));

        // Zero-duplicate, ROI-cropped binary mask construction directly from ip.
        Rectangle rb = hasSubRoi ? roi.getBounds() : new Rectangle(0, 0, w, h);
        int x0 = Math.max(0, Math.min(w - 1, rb.x));
        int y0 = Math.max(0, Math.min(h - 1, rb.y));
        int x1 = Math.max(x0 + 1, Math.min(w, rb.x + rb.width));
        int y1 = Math.max(y0 + 1, Math.min(h, rb.y + rb.height));
        int rw = x1 - x0;
        int rh = y1 - y0;

        ByteProcessor bp = new ByteProcessor(rw, rh);
        byte[] dst = (byte[]) bp.getPixels();
        short[] src16 = is16 ? (short[]) ip.getPixels() : null;
        byte[] src8 = is16 ? null : (byte[]) ip.getPixels();
        ImageProcessor roiMask = hasSubRoi ? roi.getMask() : null;
        byte[] roiMaskBytes = (roiMask instanceof ByteProcessor) ? (byte[]) roiMask.getPixels() : null;
        int roiMaskW = roiMask != null ? roiMask.getWidth() : 0;

        int roiAreaPx = 0;
        if (hasSubRoi && roiMask != null) {
            for (int ly = 0; ly < rh; ly++) {
                int sy = y0 + ly;
                int srcRow = sy * w;
                int dstRow = ly * rw;
                int mRow = (sy - rb.y) * roiMaskW;
                for (int lx = 0; lx < rw; lx++) {
                    int sx = x0 + lx;
                    int mv = roiMaskBytes != null
                        ? (roiMaskBytes[mRow + (sx - rb.x)] & 0xff)
                        : roiMask.get(sx - rb.x, sy - rb.y);
                    if (mv > 0) {
                        roiAreaPx++;
                        int v = is16 ? (src16[srcRow + sx] & 0xffff) : (src8[srcRow + sx] & 0xff);
                        if (v >= lo && v <= hi) dst[dstRow + lx] = (byte) 255;
                    }
                }
            }
        } else {
            roiAreaPx = rw * rh;
            for (int ly = 0; ly < rh; ly++) {
                int sy = y0 + ly;
                int srcRow = sy * w + x0;
                int dstRow = ly * rw;
                if (is16) {
                    for (int lx = 0; lx < rw; lx++) {
                        int v = src16[srcRow + lx] & 0xffff;
                        if (v >= lo && v <= hi) dst[dstRow + lx] = (byte) 255;
                    }
                } else {
                    for (int lx = 0; lx < rw; lx++) {
                        int v = src8[srcRow + lx] & 0xff;
                        if (v >= lo && v <= hi) dst[dstRow + lx] = (byte) 255;
                    }
                }
            }
        }

        if (watershed) {
            new EDM().toWatershed(bp);
        }
        bp.setThreshold(1, 255, ImageProcessor.NO_LUT_UPDATE);
        ImagePlus binImp = new ImagePlus("particles_v2", bp);
        ResultsTable rt = new ResultsTable();
        int opts = ParticleAnalyzer.SHOW_NONE | (excludeEdges ? ParticleAnalyzer.EXCLUDE_EDGE_PARTICLES : 0);
        int meas = Measurements.AREA | Measurements.MEAN | Measurements.CENTROID | Measurements.SHAPE_DESCRIPTORS;
        ParticleAnalyzer pa = new ParticleAnalyzer(opts, meas, rt, minArea, maxArea, minCirc, maxCirc);
        boolean ok = pa.analyze(binImp);
        List<Map<String, Object>> particles = new ArrayList<>();
        double totalArea = 0.0;
        String[] hs = rt.getHeadings();
        for (int i = 0; i < rt.size(); i++) {
            Map<String, Object> row = new LinkedHashMap<>();
            for (String heading : hs) {
                if (heading == null || heading.trim().isEmpty()) continue;
                double val = rt.getValue(heading, i);
                if ("X".equals(heading)) val += x0;
                else if ("Y".equals(heading)) val += y0;
                row.put(heading, val);
            }
            Object areaObj = row.get("Area");
            if (areaObj instanceof Number an) {
                double aVal = an.doubleValue();
                totalArea += aVal;
                row.put("area", aVal);
            }
            if (row.get("X") instanceof Number xn) row.put("x", xn.doubleValue());
            if (row.get("Y") instanceof Number yn) row.put("y", yn.doubleValue());
            if (row.get("Circ.") instanceof Number cn) row.put("circularity", cn.doubleValue());
            particles.add(row);
        }
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", ok);
        out.put("particleCount", particles.size());
        out.put("particles", particles);
        out.put("totalAreaPx", totalArea);
        out.put("roiAreaPx", roiAreaPx);
        out.put("low", lo);
        out.put("high", hi);
        out.put("autoOtsu", autoOtsu);
        out.put("watershed", watershed);
        out.put("minArea", minArea);
        out.put("maxArea", Double.isInfinite(maxArea) ? null : maxArea);
        out.put("minCircularity", minCirc);
        out.put("maxCircularity", maxCirc);
        out.put("excludeEdges", excludeEdges);
        out.put("roiApplied", hasSubRoi);
        out.put("imagejVersion", IJ.getVersion());
        if (optBool(p, "includeMask", false)) {
            int[] rgb = parseRgbColor(optString(p, "color", "#06B6D4"), 6, 182, 212);
            int alpha = optInt(p, "alpha", 96);
            int mw = optInt(p, "maxWidth", 1200);
            out.put("maskDataURL", encodeSubMaskPng(bp, w, h, x0, y0, rgb, alpha, mw));
        }
        return out;
    }

    static Map<String, Object> thresholdMask(ImageProcessor ip, Map<String, Object> p) throws Exception {
        int w = ip.getWidth(), h = ip.getHeight();
        double maxVal = ip.getBitDepth() == 16 ? 65535.0 : 255.0;
        boolean hasSubRoi = p.get("roi") instanceof Map;
        Roi roi = hasSubRoi ? parseFlexibleRoi(p, w, h) : new Roi(0, 0, w, h);
        double[] thr = resolveThresholdRange(ip, roi, p, maxVal);
        double lo = thr[0], hi = thr[1];
        boolean autoOtsu = thr[2] > 0.5;

        ip.setThreshold(lo, hi, ImageProcessor.NO_LUT_UPDATE);
        ImageStatistics inside, total;
        try {
            inside = stats(ip, roi, AREA | MEAN | LIMIT);
            total = stats(ip, roi, AREA | MEAN);
        } finally {
            ip.resetThreshold();
        }

        int[] rgb = parseRgbColor(optString(p, "color", "#F59E0B"), 245, 158, 11);
        int alpha = optInt(p, "alpha", 112);
        int mw = optInt(p, "maxWidth", 1200);
        String maskUrl = encodeDirectThresholdMaskPng(ip, hasSubRoi, roi, lo, hi, rgb, alpha, mw);

        int insideCount = inside.pixelCount;
        int totalPixels = total.pixelCount;
        double insideMean = insideCount == 0 ? 0.0 : inside.mean;
        double positivePct = totalPixels == 0 ? 0.0 : (100.0 * insideCount / totalPixels);
        double positiveIod = insideMean * insideCount;
        double aod = totalPixels == 0 ? 0.0 : (positiveIod / totalPixels);

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", true);
        out.put("maskDataURL", maskUrl);
        out.put("sourceWidth", w);
        out.put("sourceHeight", h);
        out.put("low", lo);
        out.put("high", hi);
        out.put("autoOtsu", autoOtsu);
        out.put("insideCount", insideCount);
        out.put("totalPixels", totalPixels);
        out.put("roiAreaPx", totalPixels);
        out.put("insideMean", insideMean);
        out.put("roiMean", totalPixels == 0 ? 0.0 : total.mean);
        out.put("positiveAreaPct", positivePct);
        out.put("positiveIod", positiveIod);
        out.put("aod", aod);
        out.put("roiApplied", hasSubRoi);
        out.put("imagejVersion", IJ.getVersion());
        return out;
    }

    static byte[] toByteChannel(ImageProcessor ch) {
        if (ch instanceof ByteProcessor bp) {
            byte[] src = (byte[]) bp.getPixels();
            return Arrays.copyOf(src, src.length);
        }
        ImageProcessor copy = ch.duplicate();
        if (copy.getBitDepth() == 16) {
            copy.setMinAndMax(0, 65535);
        } else {
            copy.resetMinAndMax();
        }
        ByteProcessor bp = (ByteProcessor) copy.convertToByte(true);
        return (byte[]) bp.getPixels();
    }

    static ColorProcessor toColorProcessor(ImagePlus imp) {
        ImageProcessor ip = imp.getProcessor();
        if (ip instanceof ColorProcessor cp) {
            return (ColorProcessor) cp.duplicate();
        }
        int stackSize = imp.getStackSize();
        if (stackSize >= 3) {
            ImageStack st = imp.getStack();
            int w = ip.getWidth(), h = ip.getHeight();
            byte[] r = toByteChannel(st.getProcessor(1));
            byte[] g = toByteChannel(st.getProcessor(2));
            byte[] b = toByteChannel(st.getProcessor(3));
            ColorProcessor cp = new ColorProcessor(w, h);
            cp.setRGB(r, g, b);
            return cp;
        }
        ImageProcessor copy = ip.duplicate();
        if (copy.getBitDepth() == 16) {
            copy.setMinAndMax(0, 65535);
            copy = copy.convertToByte(true);
        } else if (copy instanceof FloatProcessor || copy.getBitDepth() == 32) {
            copy.resetMinAndMax();
            copy = copy.convertToByte(true);
        }
        return (ColorProcessor) copy.convertToRGB();
    }

    static ColorProcessor rotateColor(ColorProcessor cp, double deg, double pad) {
        if (deg == 0) return cp;
        if (deg % 90 == 0) {
            ImageProcessor out = cp;
            for (int i = 0; i < ((int) (deg / 90) % 4 + 4) % 4; i++) out = out.rotateRight();
            return (ColorProcessor) out;
        }
        double c = Math.abs(Math.cos(Math.toRadians(deg))), s = Math.abs(Math.sin(Math.toRadians(deg)));
        int w = cp.getWidth(), h = cp.getHeight();
        int W = (int) Math.ceil(w * c + h * s), H = (int) Math.ceil(h * c + w * s);
        W += (W - w) & 1;
        H += (H - h) & 1;
        int padInt = Math.max(0, Math.min(255, (int) Math.round(pad)));
        ColorProcessor out = new ColorProcessor(W, H);
        out.setColor(new java.awt.Color(padInt, padInt, padInt));
        out.fill();
        out.insert(cp, (W - w) / 2, (H - h) / 2);
        out.setBackgroundValue(padInt);
        out.setInterpolationMethod(ImageProcessor.BILINEAR);
        out.rotate(deg);
        return out;
    }

    static Map<String, Object> hsbArea(Map<String, Object> p) throws Exception {
        ImagePlus imp = openImageRobust(reqString(p, "path"));
        ColorProcessor cp = toColorProcessor(imp);
        imp = null;
        double deg = optNumber(p, "angle", 0);
        double pad = optNumber(p, "pad", 255);
        if (deg != 0) {
            cp = rotateColor(cp, deg, pad);
        }
        int fullW = cp.getWidth(), fullH = cp.getHeight();
        boolean hasSubRoi = p.get("roi") instanceof Map;
        Roi roi = hasSubRoi ? parseFlexibleRoi(p, fullW, fullH) : new Roi(0, 0, fullW, fullH);
        Rectangle rb = hasSubRoi ? roi.getBounds() : new Rectangle(0, 0, fullW, fullH);
        int x0 = Math.max(0, Math.min(fullW - 1, rb.x));
        int y0 = Math.max(0, Math.min(fullH - 1, rb.y));
        int x1 = Math.max(x0 + 1, Math.min(fullW, rb.x + rb.width));
        int y1 = Math.max(y0 + 1, Math.min(fullH, rb.y + rb.height));
        int rw = x1 - x0;
        int rh = y1 - y0;

        cp.setRoi(x0, y0, rw, rh);
        ColorProcessor cropCp = (ColorProcessor) cp.crop();
        cp.resetRoi();
        ImageStack hsb = cropCp.getHSBStack();
        byte[] hBytes = (byte[]) hsb.getProcessor(1).getPixels();
        byte[] sBytes = (byte[]) hsb.getProcessor(2).getPixels();
        byte[] bBytes = (byte[]) hsb.getProcessor(3).getPixels();

        int hueMin = Math.max(0, Math.min(255, optInt(p, "hueMin", 170)));
        int hueMax = Math.max(0, Math.min(255, optInt(p, "hueMax", 225)));
        int satMin = Math.max(0, Math.min(255, optInt(p, "satMin", 100)));
        int satMax = Math.max(0, Math.min(255, optInt(p, "satMax", 255)));
        int briMin = Math.max(0, Math.min(255, optInt(p, "briMin", 0)));
        int briMax = Math.max(0, Math.min(255, optInt(p, "briMax", 200)));
        double medianRadius = Math.max(0.0, optNumber(p, "medianRadius", 8.0));
        double minArea = Math.max(0.0, optNumber(p, "minArea", 1800.0));
        boolean includeMask = optBool(p, "includeMask", true);

        ByteProcessor maskBp = new ByteProcessor(rw, rh);
        byte[] dst = (byte[]) maskBp.getPixels();
        ImageProcessor roiMask = hasSubRoi ? roi.getMask() : null;
        byte[] roiMaskBytes = (roiMask instanceof ByteProcessor) ? (byte[]) roiMask.getPixels() : null;
        int roiMaskW = roiMask != null ? roiMask.getWidth() : 0;

        int roiAreaPx = 0;
        boolean wrapHue = hueMin > hueMax;
        if (hasSubRoi && roiMask != null) {
            for (int ly = 0; ly < rh; ly++) {
                int sy = y0 + ly;
                int rowOff = ly * rw;
                int mRow = (sy - rb.y) * roiMaskW;
                for (int lx = 0; lx < rw; lx++) {
                    int sx = x0 + lx;
                    int mv = roiMaskBytes != null
                        ? (roiMaskBytes[mRow + (sx - rb.x)] & 0xff)
                        : roiMask.get(sx - rb.x, sy - rb.y);
                    if (mv > 0) {
                        roiAreaPx++;
                        int idx = rowOff + lx;
                        int hv = hBytes[idx] & 0xff;
                        int sv = sBytes[idx] & 0xff;
                        int bv = bBytes[idx] & 0xff;
                        boolean hOk = wrapHue ? (hv >= hueMin || hv <= hueMax) : (hv >= hueMin && hv <= hueMax);
                        if (hOk && sv >= satMin && sv <= satMax && bv >= briMin && bv <= briMax) {
                            dst[idx] = (byte) 255;
                        }
                    }
                }
            }
        } else {
            roiAreaPx = rw * rh;
            int total = rw * rh;
            for (int idx = 0; idx < total; idx++) {
                int hv = hBytes[idx] & 0xff;
                int sv = sBytes[idx] & 0xff;
                int bv = bBytes[idx] & 0xff;
                boolean hOk = wrapHue ? (hv >= hueMin || hv <= hueMax) : (hv >= hueMin && hv <= hueMax);
                if (hOk && sv >= satMin && sv <= satMax && bv >= briMin && bv <= briMax) {
                    dst[idx] = (byte) 255;
                }
            }
        }

        if (medianRadius > 0.0) {
            new RankFilters().rank(maskBp, medianRadius, RankFilters.MEDIAN);
            if (hasSubRoi && roiMask != null) {
                for (int ly = 0; ly < rh; ly++) {
                    int sy = y0 + ly;
                    int rowOff = ly * rw;
                    int mRow = (sy - rb.y) * roiMaskW;
                    for (int lx = 0; lx < rw; lx++) {
                        int sx = x0 + lx;
                        int mv = roiMaskBytes != null
                            ? (roiMaskBytes[mRow + (sx - rb.x)] & 0xff)
                            : roiMask.get(sx - rb.x, sy - rb.y);
                        if (mv == 0) dst[rowOff + lx] = 0;
                    }
                }
            }
        }

        maskBp.setThreshold(1, 255, ImageProcessor.NO_LUT_UPDATE);
        ImagePlus binImp = new ImagePlus("hsb_area_bin", maskBp);
        ResultsTable rt = new ResultsTable();
        int paOpts = includeMask ? ParticleAnalyzer.SHOW_MASKS : ParticleAnalyzer.SHOW_NONE;
        ParticleAnalyzer pa = new ParticleAnalyzer(paOpts, Measurements.AREA, rt, minArea, Double.POSITIVE_INFINITY, 0.0, 1.0);
        pa.setHideOutputImage(true);
        boolean ok = pa.analyze(binImp);
        double stainAreaPx = 0.0;
        int regionCount = rt.size();
        for (int i = 0; i < regionCount; i++) {
            double aVal = rt.getValue("Area", i);
            if (!Double.isNaN(aVal) && aVal > 0) stainAreaPx += aVal;
        }
        double stainAreaPct = roiAreaPx > 0 ? (100.0 * stainAreaPx / roiAreaPx) : 0.0;

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("ok", ok);
        out.put("stainAreaPct", stainAreaPct);
        out.put("stainAreaPx", stainAreaPx);
        out.put("roiAreaPx", roiAreaPx);
        out.put("regionCount", regionCount);
        out.put("hueRange", List.of(hueMin, hueMax));
        out.put("satRange", List.of(satMin, satMax));
        out.put("briRange", List.of(briMin, briMax));
        out.put("medianRadius", medianRadius);
        out.put("minArea", minArea);
        out.put("roiApplied", hasSubRoi);
        out.put("sourceWidth", fullW);
        out.put("sourceHeight", fullH);
        out.put("imagejVersion", IJ.getVersion());
        if (includeMask) {
            ImagePlus outImp = pa.getOutputImage();
            ByteProcessor outBp = (outImp != null && outImp.getProcessor() instanceof ByteProcessor bpx)
                ? bpx
                : new ByteProcessor(rw, rh);
            int[] rgb = parseRgbColor(optString(p, "color", "#8B5CF6"), 139, 92, 246);
            int alpha = optInt(p, "alpha", 116);
            int mw = optInt(p, "maxWidth", 1200);
            out.put("maskDataURL", encodeSubMaskPng(outBp, fullW, fullH, x0, y0, rgb, alpha, mw));
        }
        return out;
    }

    static Object displayRgb(Map<String, Object> p) throws Exception {
        ImagePlus imp = openImageRobust(reqString(p, "path"));
        ImageProcessor ip = imp.getProcessor();
        if (!(ip instanceof ColorProcessor) && imp.getStackSize() >= 3) {
            ip = toColorProcessor(imp);
        } else if (ip instanceof FloatProcessor || ip.getBitDepth() == 32) {
            ip.resetMinAndMax();
            ip = ip.convertToByte(true);
        }
        double deg = optNumber(p, "angle", 0);
        double pad = optNumber(p, "pad", 0);
        if (deg != 0) {
            if (ip instanceof ColorProcessor cp) {
                ip = rotateColor(cp, deg, pad);
            } else {
                ip = rotate(ip, deg, pad);
            }
        }
        int mw = optInt(p, "mw", 1200);
        if (mw > 0 && ip.getWidth() > mw) {
            int nh = Math.max(1, (int) Math.round(ip.getHeight() * (mw / (double) ip.getWidth())));
            ip = ip.resize(mw, nh, true);
        }
        return List.of("data:image/png;base64," + png(ip), ip.getWidth(), ip.getHeight());
    }

    static Object run(Map<String, Object> p) throws Exception {
        String op = reqString(p, "op");
        if (op.equals("version")) return IJ.getVersion();
        if (op.equals("display_rgb")) return displayRgb(p);
        if (op.equals("hsb_area")) return hsbArea(p);
        ImageProcessor src = source(p);
        if (src == null) return "miss";
        ImageProcessor ip = rotate(src, optNumber(p, "angle", 0), optNumber(p, "pad", 255));
        if (op.equals("particles_v2")) return particlesV2(ip, p);
        if (op.equals("threshold_mask")) return thresholdMask(ip, p);
        int w = ip.getWidth(), h = ip.getHeight();
        Roi roi = p.containsKey("roi") ? buildRoi(p, w, h) : new Roi(0, 0, w, h);
        switch (op) {
            case "size":
                return List.of(w, h, ip.getBitDepth());
            case "measure": {
                List<Object> results = new ArrayList<>();
                for (Object item : (List<?>) p.get("boxes")) {
                    Roi r = buildRoi(Map.of("roi", item), w, h);
                    ImageStatistics a = stats(ip, r, AREA | MEAN | MIN_MAX);
                    results.add(Map.of("areaPx", a.pixelCount, "mean", a.mean, "rawIntDen", a.mean * a.pixelCount));
                }
                return results;
            }
            case "boxes":
                return boxes(ip, p);
            case "limit": {
                double lo;
                if (p.get("low") == null) {
                    ip.setRoi(roi);
                    try {
                        lo = new AutoThresholder().getThreshold("Otsu", ip.getHistogram()) + 1;
                    } finally {
                        ip.resetRoi();
                    }
                } else lo = reqNumber(p, "low");
                double hi = reqNumber(p, "high");
                if (lo > hi) throw new IllegalArgumentException();
                ip.setThreshold(lo, hi, ImageProcessor.NO_LUT_UPDATE);
                try {
                    ImageStatistics a = stats(ip, roi, AREA | MEAN | LIMIT);
                    return Map.of("insideCount", a.pixelCount, "insideMean", a.pixelCount == 0 ? 0 : a.mean, "low", lo, "high", hi);
                } finally {
                    ip.resetThreshold();
                }
            }
            case "profile": {
                ImageProcessor part = crop(ip, roi);
                double radius = optNumber(p, "radius", 0);
                if (radius > 0) new BackgroundSubtracter().rollingBallBackground(part, radius, false, Boolean.TRUE.equals(p.get("dark")), false, true, true);
                ImagePlus imp = new ImagePlus("profile", part);
                imp.setRoi(0, 0, part.getWidth(), part.getHeight());
                return Arrays.stream(new ProfilePlot(imp, "y".equals(p.get("axis"))).getProfile()).boxed().toList();
            }
            case "membrane": {
                int x = Math.max(1, (int) (w * .06)), y = Math.max(1, (int) (h * .06));
                ShapeRoi border = new ShapeRoi(new Roi(0, 0, w, h));
                border.not(new ShapeRoi(new Roi(x, y, w - 2 * x, h - 2 * y)));
                ImageStatistics b = stats(ip, border, MEDIAN | STD_DEV);
                double tolerance = Math.max(12, Math.min(60, b.stdDev * 3.5 + 10));
                ImageProcessor part = crop(ip, roi);
                part.setThreshold(Math.max(0, b.median - tolerance), Math.min(255, b.median + tolerance), ImageProcessor.NO_LUT_UPDATE);
                ImageProcessor mask = part.createMask();
                mask.invert();
                ImagePlus imp = new ImagePlus("membrane", mask);
                imp.setRoi(0, 0, mask.getWidth(), mask.getHeight());
                double[] profile = new ProfilePlot(imp, "y".equals(p.get("axis"))).getProfile();
                return List.of(b.median, Arrays.stream(profile).map(v -> v / 255).boxed().toList());
            }
            case "hist": {
                ip.setRoi(roi);
                try {
                    return Arrays.stream(ip.getHistogram()).boxed().toList();
                } finally {
                    ip.resetRoi();
                }
            }
            case "display": {
                ImageProcessor copy = crop(ip, roi);
                int mw = optInt(p, "mw", w), mh = optInt(p, "mh", h);
                double scale = Math.min(1, Math.min(mw / (double) copy.getWidth(), mh / (double) copy.getHeight()));
                if (scale < 1) copy = copy.resize(Math.max(1, (int) Math.round(copy.getWidth() * scale)), Math.max(1, (int) Math.round(copy.getHeight() * scale)), true);
                return List.of(png(copy), copy.getWidth(), copy.getHeight());
            }
            case "native": {
                String outFile = optString(p, "outFile", "");
                double[] fRange = floatRangeCache.get(optString(p, "key", ""));
                Map<String, Object> nativeMeta = null;
                if (fRange != null) {
                    nativeMeta = new LinkedHashMap<>();
                    nativeMeta.put("float32Converted", true);
                    nativeMeta.put("floatMin", fRange[0]);
                    nativeMeta.put("floatMax", fRange[1]);
                }
                boolean useTempFile = !outFile.isEmpty() || ((long) w * (long) h >= NATIVE_TEMP_FILE_PIXEL_THRESHOLD);
                if (useTempFile) {
                    File target = !outFile.isEmpty()
                        ? new File(outFile)
                        : File.createTempFile("labarchive-ij-native-", ".raw");
                    try (FileOutputStream fos = new FileOutputStream(target)) {
                        if (ip.getBitDepth() == 16) {
                            short[] px = (short[]) ip.getPixels();
                            byte[] buf = new byte[65536];
                            int total = px.length;
                            int i = 0;
                            while (i < total) {
                                int chunkShorts = Math.min(total - i, buf.length / 2);
                                for (int j = 0; j < chunkShorts; j++) {
                                    short s = px[i + j];
                                    buf[j * 2] = (byte) (s & 0xff);
                                    buf[j * 2 + 1] = (byte) ((s >>> 8) & 0xff);
                                }
                                fos.write(buf, 0, chunkShorts * 2);
                                i += chunkShorts;
                            }
                        } else {
                            fos.write((byte[]) ip.getPixels());
                        }
                    }
                    if (nativeMeta != null) {
                        return List.of(w, h, ip.getBitDepth(), "", target.getAbsolutePath(), nativeMeta);
                    }
                    return List.of(w, h, ip.getBitDepth(), "", target.getAbsolutePath());
                }
                byte[] raw;
                if (ip.getBitDepth() == 16) {
                    raw = new byte[w * h * 2];
                    ByteBuffer.wrap(raw).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().put((short[]) ip.getPixels());
                } else raw = (byte[]) ip.getPixels();
                if (nativeMeta != null) {
                    return List.of(w, h, ip.getBitDepth(), Base64.getEncoder().encodeToString(raw), "", nativeMeta);
                }
                return List.of(w, h, ip.getBitDepth(), Base64.getEncoder().encodeToString(raw));
            }
            default:
                throw new IllegalArgumentException();
        }
    }

    public static void main(String[] args) throws Exception {
        PrintStream out = System.out;
        System.setOut(System.err);
        BufferedReader reader = new BufferedReader(new InputStreamReader(System.in, java.nio.charset.StandardCharsets.UTF_8));
        for (String line; (line = reader.readLine()) != null; ) {
            try {
                out.println(MiniJson.stringify(run(params(MiniJson.parse(line)))));
            } catch (OutOfMemoryError oom) {
                clearCache();
                System.gc();
                Map<String, Object> err = new LinkedHashMap<>();
                err.put("error", "OutOfMemoryError");
                err.put("message", String.valueOf(oom.getMessage()));
                out.println(MiniJson.stringify(err));
            } catch (Throwable e) {
                Map<String, Object> err = new LinkedHashMap<>();
                err.put("error", e.getClass().getSimpleName());
                err.put("message", String.valueOf(e.getMessage()));
                out.println(MiniJson.stringify(err));
            }
        }
    }
}
