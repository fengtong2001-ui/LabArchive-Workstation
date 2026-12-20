import ij.IJ;
import ij.ImagePlus;
import ij.gui.OvalRoi;
import ij.gui.PolygonRoi;
import ij.gui.Roi;
import ij.io.FileSaver;
import ij.io.Opener;
import ij.measure.Calibration;
import ij.measure.Measurements;
import ij.measure.ResultsTable;
import ij.plugin.filter.Analyzer;
import ij.plugin.filter.ParticleAnalyzer;
import ij.process.ByteProcessor;
import ij.process.ImageProcessor;
import ij.process.ImageStatistics;
import ij.process.ShortProcessor;

import java.awt.GraphicsEnvironment;
import java.io.BufferedReader;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Thin persistent ImageJ1 headless helper (JSON-RPC line protocol over stdio).
 *
 * Uses only explicit ImageJ Java APIs (ImagePlus/ImageProcessor/Roi/Calibration/
 * ImageStatistics/Analyzer/ParticleAnalyzer/Opener/ResultsTable/FileSaver).
 * Never starts a GUI; standard output is reserved for JSON responses and ImageJ
 * console output is redirected to stderr.
 */
public class ImageJHelper {
    static final String HELPER_VERSION = "ij-helper/1.0.0";
    static final Map<String, ImagePlus> IMAGES = new LinkedHashMap<>();
    static final Map<String, String> SOURCE_PATHS = new HashMap<>();
    static PrintStream PROTOCOL;

    static class HelperError extends Exception {
        String code;
        String reason;
        Map<String, Object> details;
        boolean recoverable;
        List<String> actions;

        HelperError(String code, String message, String reason) {
            this(code, message, reason, new LinkedHashMap<>(), false, Arrays.asList("none"));
        }

        HelperError(String code, String message, String reason, Map<String, Object> details,
                    boolean recoverable, List<String> actions) {
            super(message);
            this.code = code;
            this.reason = reason == null ? code : reason;
            this.details = details == null ? new LinkedHashMap<>() : details;
            this.recoverable = recoverable;
            this.actions = actions == null ? Arrays.asList("none") : actions;
        }
    }

    // ---------------------------------------------------------------- Mini JSON
    static class MiniJson {
        final String s;
        int pos;

        MiniJson(String s) {
            this.s = s;
        }

        static Object parse(String text) throws Exception {
            MiniJson p = new MiniJson(text);
            p.ws();
            Object v = p.value();
            p.ws();
            if (p.pos != p.s.length()) {
                throw new Exception("trailing JSON characters");
            }
            return v;
        }

        void ws() {
            while (pos < s.length() && Character.isWhitespace(s.charAt(pos))) pos++;
        }

        Object value() throws Exception {
            ws();
            if (pos >= s.length()) throw new Exception("unexpected end of JSON");
            char c = s.charAt(pos);
            if (c == '{') return object();
            if (c == '[') return array();
            if (c == '"') return string();
            if (c == 't' && s.startsWith("true", pos)) { pos += 4; return Boolean.TRUE; }
            if (c == 'f' && s.startsWith("false", pos)) { pos += 5; return Boolean.FALSE; }
            if (c == 'n' && s.startsWith("null", pos)) { pos += 4; return null; }
            return number();
        }

        Map<String, Object> object() throws Exception {
            Map<String, Object> out = new LinkedHashMap<>();
            pos++;
            ws();
            if (pos < s.length() && s.charAt(pos) == '}') { pos++; return out; }
            while (true) {
                ws();
                String key = string();
                ws();
                if (pos >= s.length() || s.charAt(pos) != ':') throw new Exception("expected ':'");
                pos++;
                out.put(key, value());
                ws();
                if (pos >= s.length()) throw new Exception("unexpected end of object");
                char c = s.charAt(pos++);
                if (c == '}') return out;
                if (c != ',') throw new Exception("expected ',' or '}'");
            }
        }

        List<Object> array() throws Exception {
            List<Object> out = new ArrayList<>();
            pos++;
            ws();
            if (pos < s.length() && s.charAt(pos) == ']') { pos++; return out; }
            while (true) {
                out.add(value());
                ws();
                if (pos >= s.length()) throw new Exception("unexpected end of array");
                char c = s.charAt(pos++);
                if (c == ']') return out;
                if (c != ',') throw new Exception("expected ',' or ']'");
            }
        }

        String string() throws Exception {
            if (pos >= s.length() || s.charAt(pos) != '"') throw new Exception("expected string");
            pos++;
            StringBuilder sb = new StringBuilder();
            while (pos < s.length()) {
                char c = s.charAt(pos++);
                if (c == '"') return sb.toString();
                if (c == '\\') {
                    if (pos >= s.length()) throw new Exception("bad escape");
                    char e = s.charAt(pos++);
                    switch (e) {
                        case '"': sb.append('"'); break;
                        case '\\': sb.append('\\'); break;
                        case '/': sb.append('/'); break;
                        case 'b': sb.append('\b'); break;
                        case 'f': sb.append('\f'); break;
                        case 'n': sb.append('\n'); break;
                        case 'r': sb.append('\r'); break;
                        case 't': sb.append('\t'); break;
                        case 'u':
                            if (pos + 4 > s.length()) throw new Exception("bad unicode escape");
                            sb.append((char) Integer.parseInt(s.substring(pos, pos + 4), 16));
                            pos += 4;
                            break;
                        default:
                            throw new Exception("bad escape");
                    }
                } else {
                    sb.append(c);
                }
            }
            throw new Exception("unterminated string");
        }

        Object number() throws Exception {
            int start = pos;
            if (pos < s.length() && (s.charAt(pos) == '-' || s.charAt(pos) == '+')) pos++;
            boolean isFloat = false;
            while (pos < s.length()) {
                char c = s.charAt(pos);
                if (c >= '0' && c <= '9') { pos++; }
                else if (c == '.' || c == 'e' || c == 'E' || c == '+' || c == '-') {
                    if (c == '.' || c == 'e' || c == 'E') isFloat = true;
                    pos++;
                } else break;
            }
            String text = s.substring(start, pos);
            if (text.isEmpty()) throw new Exception("invalid JSON value");
            if (isFloat) return Double.parseDouble(text);
            return Long.parseLong(text);
        }

        static String stringify(Object o) {
            if (o == null) return "null";
            if (o instanceof Boolean) return ((Boolean) o) ? "true" : "false";
            if (o instanceof Number) {
                if (o instanceof Double || o instanceof Float) {
                    double d = ((Number) o).doubleValue();
                    if (Double.isNaN(d) || Double.isInfinite(d)) return "null";
                    return Double.toString(d);
                }
                return o.toString();
            }
            if (o instanceof Map) {
                StringBuilder sb = new StringBuilder("{");
                boolean first = true;
                for (Object entryObj : ((Map<?, ?>) o).entrySet()) {
                    Map.Entry<?, ?> e = (Map.Entry<?, ?>) entryObj;
                    if (!first) sb.append(',');
                    first = false;
                    sb.append(quote(String.valueOf(e.getKey()))).append(':').append(stringify(e.getValue()));
                }
                return sb.append('}').toString();
            }
            if (o instanceof List) {
                StringBuilder sb = new StringBuilder("[");
                boolean first = true;
                for (Object x : (List<?>) o) {
                    if (!first) sb.append(',');
                    first = false;
                    sb.append(stringify(x));
                }
                return sb.append(']').toString();
            }
            return quote(String.valueOf(o));
        }

        static String quote(String s) {
            StringBuilder sb = new StringBuilder("\"");
            for (int i = 0; i < s.length(); i++) {
                char c = s.charAt(i);
                switch (c) {
                    case '"': sb.append("\\\""); break;
                    case '\\': sb.append("\\\\"); break;
                    case '\n': sb.append("\\n"); break;
                    case '\r': sb.append("\\r"); break;
                    case '\t': sb.append("\\t"); break;
                    case '\b': sb.append("\\b"); break;
                    case '\f': sb.append("\\f"); break;
                    default:
                        if (c < 0x20) sb.append(String.format("\\u%04x", (int) c));
                        else sb.append(c);
                }
            }
            return sb.append('"').toString();
        }
    }

    // ---------------------------------------------------------------- param helpers
    static Map<String, Object> params(Object raw) {
        if (raw instanceof Map) {
            @SuppressWarnings("unchecked")
            Map<String, Object> out = (Map<String, Object>) raw;
            return out;
        }
        return new LinkedHashMap<>();
    }

    static String reqString(Map<String, Object> p, String key) throws HelperError {
        Object v = p.get(key);
        if (!(v instanceof String) || ((String) v).isEmpty()) {
            throw new HelperError("invalid_request", "missing or invalid string parameter: " + key,
                                  "invalid_parameter");
        }
        return (String) v;
    }

    static String optString(Map<String, Object> p, String key, String dflt) {
        Object v = p.get(key);
        return v instanceof String ? (String) v : dflt;
    }

    static double reqNumber(Map<String, Object> p, String key) throws HelperError {
        Object v = p.get(key);
        if (!(v instanceof Number)) {
            throw new HelperError("invalid_request", "missing or invalid number parameter: " + key,
                                  "invalid_parameter");
        }
        double d = ((Number) v).doubleValue();
        if (Double.isNaN(d) || Double.isInfinite(d)) {
            throw new HelperError("validation_failed", "non-finite number parameter: " + key,
                                  "non_finite_value");
        }
        return d;
    }

    static double optNumber(Map<String, Object> p, String key, double dflt) {
        Object v = p.get(key);
        if (v instanceof Number) return ((Number) v).doubleValue();
        return dflt;
    }

    static int reqInt(Map<String, Object> p, String key) throws HelperError {
        Object v = p.get(key);
        if (!(v instanceof Number) || v instanceof Double || v instanceof Float) {
            throw new HelperError("invalid_request", "missing or invalid integer parameter: " + key,
                                  "invalid_parameter");
        }
        return ((Number) v).intValue();
    }

    static int optInt(Map<String, Object> p, String key, int dflt) {
        Object v = p.get(key);
        if (v instanceof Number && !(v instanceof Double) && !(v instanceof Float)) {
            return ((Number) v).intValue();
        }
        return dflt;
    }

    static ImagePlus image(Map<String, Object> p) throws HelperError {
        String id = reqString(p, "imageId");
        ImagePlus imp = IMAGES.get(id);
        if (imp == null) {
            Map<String, Object> details = new LinkedHashMap<>();
            details.put("imageId", id);
            throw new HelperError("not_found", "imageId is not loaded: " + id, "image_not_found",
                                  details, true, Arrays.asList("reload"));
        }
        return imp;
    }

    static String hex(byte[] data) throws Exception {
        StringBuilder sb = new StringBuilder();
        for (byte b : data) sb.append(String.format("%02x", b & 0xff));
        return sb.toString();
    }

    static String sha256(byte[] data) throws Exception {
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        return hex(md.digest(data));
    }

    static byte[] rawBytes(ImagePlus imp, int bitDepth) {
        int w = imp.getWidth();
        int h = imp.getHeight();
        ImageProcessor ip = imp.getProcessor();
        if (bitDepth == 8) {
            byte[] out = new byte[w * h];
            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    out[y * w + x] = (byte) (ip.get(x, y) & 0xff);
                }
            }
            return out;
        }
        byte[] out = new byte[w * h * 2];
        int k = 0;
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                int v = ip.get(x, y) & 0xffff;
                out[k++] = (byte) ((v >> 8) & 0xff);
                out[k++] = (byte) (v & 0xff);
            }
        }
        return out;
    }

    static String rawPixelHash(ImagePlus imp) throws Exception {
        int w = imp.getWidth();
        int h = imp.getHeight();
        int bd = imp.getBitDepth();
        byte[] pixels = rawBytes(imp, bd);
        String header = "labarchive.image.raw.v1\n" + w + "x" + h + "x" + bd + "\n";
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        md.update(header.getBytes(StandardCharsets.US_ASCII));
        md.update(pixels);
        return hex(md.digest());
    }

    static Map<String, Object> calibrationMap(Calibration cal) {
        Map<String, Object> out = new LinkedHashMap<>();
        double pw = cal.pixelWidth;
        double ph = cal.pixelHeight;
        String unit = cal.getUnit();
        if (unit == null || unit.isEmpty()) unit = "pixel";
        out.put("pixelWidth", pw);
        out.put("pixelHeight", ph);
        out.put("pixelArea", pw * ph);
        out.put("unit", unit);
        out.put("unitLabel", "um".equals(unit) ? "µm" : unit);
        out.put("scaled", cal.scaled());
        out.put("imagejClass", "ij.measure.Calibration");
        return out;
    }

    static Map<String, Object> imageInfo(ImagePlus imp, String imageId) throws Exception {
        ImageProcessor ip = imp.getProcessor();
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("imageId", imageId);
        out.put("title", imp.getTitle());
        out.put("width", imp.getWidth());
        out.put("height", imp.getHeight());
        out.put("bitDepth", imp.getBitDepth());
        out.put("processorClass", ip.getClass().getName());
        out.put("imagePlusClass", imp.getClass().getName());
        out.put("imagejVersion", IJ.getVersion());
        out.put("rawPixelHash", rawPixelHash(imp));
        out.put("calibration", calibrationMap(imp.getCalibration()));
        out.put("sourcePath", SOURCE_PATHS.get(imageId));
        return out;
    }

    // ---------------------------------------------------------------- ROI
    static Roi buildRoi(Map<String, Object> p, int width, int height) throws HelperError {
        Object rawRoi = p.get("roi");
        if (!(rawRoi instanceof Map)) {
            throw new HelperError("invalid_request", "roi must be an object", "invalid_roi");
        }
        Map<String, Object> roi = params(rawRoi);
        String kind = optString(roi, "kind", "rectangle");
        if ("rectangle".equals(kind) || "rect".equals(kind)) {
            int x = reqInt(roi, "x");
            int y = reqInt(roi, "y");
            int w = reqInt(roi, "width");
            int h = reqInt(roi, "height");
            checkRect(x, y, w, h, width, height);
            return new Roi(x, y, w, h);
        }
        if ("ellipse".equals(kind) || "oval".equals(kind)) {
            int x = reqInt(roi, "x");
            int y = reqInt(roi, "y");
            int w = reqInt(roi, "width");
            int h = reqInt(roi, "height");
            checkRect(x, y, w, h, width, height);
            return new OvalRoi(x, y, w, h);
        }
        if ("polygon".equals(kind)) {
            Object xsRaw = roi.get("xpoints");
            Object ysRaw = roi.get("ypoints");
            if (!(xsRaw instanceof List) || !(ysRaw instanceof List)) {
                throw new HelperError("invalid_request", "polygon roi requires xpoints/ypoints arrays",
                                      "invalid_roi");
            }
            List<?> xsList = (List<?>) xsRaw;
            List<?> ysList = (List<?>) ysRaw;
            if (xsList.size() != ysList.size() || xsList.size() < 3) {
                throw new HelperError("invalid_request", "polygon roi requires at least 3 matching points",
                                      "invalid_roi");
            }
            int n = xsList.size();
            int[] xs = new int[n];
            int[] ys = new int[n];
            for (int i = 0; i < n; i++) {
                Object xo = xsList.get(i);
                Object yo = ysList.get(i);
                if (!(xo instanceof Number) || !(yo instanceof Number)
                        || xo instanceof Double || yo instanceof Double) {
                    throw new HelperError("invalid_request", "polygon coordinates must be integers",
                                          "invalid_roi");
                }
                int x = ((Number) xo).intValue();
                int y = ((Number) yo).intValue();
                if (x < 0 || y < 0 || x >= width || y >= height) {
                    Map<String, Object> d = new LinkedHashMap<>();
                    d.put("point", Arrays.asList(x, y));
                    d.put("image", Arrays.asList(width, height));
                    throw new HelperError("validation_failed", "polygon point outside image bounds",
                                          "roi_out_of_bounds", d, true, Arrays.asList("reload"));
                }
                xs[i] = x;
                ys[i] = y;
            }
            return new PolygonRoi(xs, ys, n, Roi.POLYGON);
        }
        throw new HelperError("unsupported_operation", "unsupported ROI kind: " + kind,
                              "unsupported_roi_kind", new LinkedHashMap<>(), false,
                              Arrays.asList("reselect"));
    }

    static void checkRect(int x, int y, int w, int h, int width, int height) throws HelperError {
        if (w <= 0 || h <= 0 || x < 0 || y < 0 || x + w > width || y + h > height) {
            Map<String, Object> d = new LinkedHashMap<>();
            d.put("roi", Arrays.asList(x, y, w, h));
            d.put("image", Arrays.asList(width, height));
            throw new HelperError("validation_failed", "ROI is outside image bounds",
                                  "roi_out_of_bounds", d, true, Arrays.asList("reload"));
        }
    }

    // ---------------------------------------------------------------- dispatch
    static Object dispatch(String method, Map<String, Object> p) throws Exception {
        if ("ping".equals(method)) {
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("helper", HELPER_VERSION);
            out.put("imagejVersion", IJ.getVersion());
            out.put("imagejVersionFull", IJ.getFullVersion());
            out.put("javaVersion", System.getProperty("java.version"));
            out.put("javaVendor", System.getProperty("java.vendor"));
            out.put("javaVmName", System.getProperty("java.vm.name"));
            out.put("headless", GraphicsEnvironment.isHeadless());
            out.put("javaAwtHeadless", System.getProperty("java.awt.headless"));
            out.put("appleUiElement", System.getProperty("apple.awt.UIElement"));
            out.put("loadedImages", new ArrayList<>(IMAGES.keySet()));
            out.put("forbiddenGuiApisLoaded", "none");
            return out;
        }
        if ("open_image".equals(method)) {
            String imageId = reqString(p, "imageId");
            String path = reqString(p, "path");
            File f = new File(path);
            if (!f.isFile()) {
                Map<String, Object> d = new LinkedHashMap<>();
                d.put("path", path);
                throw new HelperError("not_found", "image file not found", "image_file_not_found", d,
                                      true, Arrays.asList("reload"));
            }
            Opener opener = new Opener();
            opener.setSilentMode(true);
            opener.doNotUseBioFormats();
            ImagePlus imp = opener.openImage(path);
            if (imp == null) {
                Map<String, Object> d = new LinkedHashMap<>();
                d.put("path", path);
                throw new HelperError("validation_failed", "ImageJ Opener could not read the image",
                                      "image_open_failed", d, true, Arrays.asList("reload"));
            }
            int bd = imp.getBitDepth();
            ImageProcessor ip = imp.getProcessor();
            if (bd != 8 && bd != 16) {
                imp.close();
                Map<String, Object> d = new LinkedHashMap<>();
                d.put("bitDepth", bd);
                d.put("processorClass", ip == null ? null : ip.getClass().getName());
                throw new HelperError("unsupported_capability",
                                      "only 8-bit/16-bit grayscale images are supported",
                                      "unsupported_image_type", d, false, Arrays.asList("reselect"));
            }
            if (ip instanceof ByteProcessor || ip instanceof ShortProcessor) {
                // grayscale 8/16-bit accepted
            } else {
                imp.close();
                Map<String, Object> d = new LinkedHashMap<>();
                d.put("processorClass", ip == null ? null : ip.getClass().getName());
                throw new HelperError("unsupported_capability",
                                      "only grayscale ByteProcessor/ShortProcessor images are supported",
                                      "unsupported_image_type", d, false, Arrays.asList("reselect"));
            }
            IMAGES.put(imageId, imp);
            SOURCE_PATHS.put(imageId, path);
            Map<String, Object> info = imageInfo(imp, imageId);
            info.put("imageFormat", Opener.getFileFormat(path));
            return info;
        }
        if ("close_image".equals(method)) {
            String imageId = reqString(p, "imageId");
            ImagePlus imp = IMAGES.remove(imageId);
            SOURCE_PATHS.remove(imageId);
            if (imp != null) imp.close();
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("imageId", imageId);
            out.put("closed", imp != null);
            return out;
        }
        if ("image_info".equals(method)) {
            ImagePlus imp = image(p);
            return imageInfo(imp, reqString(p, "imageId"));
        }
        if ("pixel_hash".equals(method)) {
            ImagePlus imp = image(p);
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("imageId", reqString(p, "imageId"));
            out.put("width", imp.getWidth());
            out.put("height", imp.getHeight());
            out.put("bitDepth", imp.getBitDepth());
            out.put("rawPixelHash", rawPixelHash(imp));
            return out;
        }
        if ("set_pixel".equals(method)) {
            ImagePlus imp = image(p);
            int x = reqInt(p, "x");
            int y = reqInt(p, "y");
            int value = reqInt(p, "value");
            int max = (1 << imp.getBitDepth()) - 1;
            if (x < 0 || y < 0 || x >= imp.getWidth() || y >= imp.getHeight()
                    || value < 0 || value > max) {
                throw new HelperError("validation_failed", "pixel coordinates/value out of range",
                                      "invalid_pixel", new LinkedHashMap<>(), true,
                                      Arrays.asList("reload"));
            }
            ImageProcessor ip = imp.getProcessor();
            ip.set(x, y, value);
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("imageId", reqString(p, "imageId"));
            out.put("x", x);
            out.put("y", y);
            out.put("value", value);
            out.put("rawPixelHash", rawPixelHash(imp));
            out.put("bitDepth", imp.getBitDepth());
            return out;
        }
        if ("set_calibration".equals(method)) {
            ImagePlus imp = image(p);
            double pw = reqNumber(p, "pixelWidth");
            double ph = reqNumber(p, "pixelHeight");
            if (pw <= 0 || ph <= 0) {
                throw new HelperError("validation_failed", "pixelWidth/pixelHeight must be positive",
                                      "invalid_calibration", new LinkedHashMap<>(), true,
                                      Arrays.asList("reload"));
            }
            String unit = optString(p, "unit", "um");
            if (unit.isEmpty()) {
                throw new HelperError("validation_failed", "unit must be non-empty",
                                      "invalid_calibration", new LinkedHashMap<>(), true,
                                      Arrays.asList("reload"));
            }
            Calibration cal = imp.getCalibration();
            cal.pixelWidth = pw;
            cal.pixelHeight = ph;
            cal.setUnit(unit);
            imp.setCalibration(cal);
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("imageId", reqString(p, "imageId"));
            out.put("calibration", calibrationMap(cal));
            out.put("rawPixelHash", rawPixelHash(imp));
            return out;
        }
        if ("measure_roi".equals(method)) {
            ImagePlus imp = image(p);
            Roi roi = buildRoi(p, imp.getWidth(), imp.getHeight());
            Calibration cal = imp.getCalibration();
            int flags = ImageStatistics.AREA | ImageStatistics.MEAN | ImageStatistics.STD_DEV
                    | ImageStatistics.MIN_MAX | ImageStatistics.CENTROID
                    | ImageStatistics.CENTER_OF_MASS | ImageStatistics.INTEGRATED_DENSITY;
            ImageProcessor dup = imp.getProcessor().duplicate();
            dup.setRoi(roi);
            ImageStatistics stats = ImageStatistics.getStatistics(dup, flags, cal);
            ResultsTable rt = new ResultsTable();
            Analyzer.setMeasurements(flags);
            Analyzer analyzer = new Analyzer(imp, rt);
            analyzer.saveResults(stats, roi);
            if (rt.size() < 1) {
                throw new HelperError("internal_error", "ImageJ Analyzer produced no result row",
                                      "analyzer_failed", new LinkedHashMap<>(), true,
                                      Arrays.asList("retry"));
            }
            String[] headings = rt.getHeadings();
            Map<String, Object> row = new LinkedHashMap<>();
            List<String> columns = new ArrayList<>();
            for (String h : headings) {
                if (h == null || h.trim().isEmpty()) continue;
                columns.add(h);
                row.put(h, rt.getValue(h, 0));
            }
            double intDen = rt.columnExists("IntDen") ? rt.getValue("IntDen", 0)
                    : stats.area * stats.mean;
            double rawIntDen = rt.columnExists("RawIntDen") ? rt.getValue("RawIntDen", 0)
                    : stats.pixelCount * stats.mean;
            double xCM = rt.columnExists("XM") ? rt.getValue("XM", 0) : stats.xCenterOfMass;
            double yCM = rt.columnExists("YM") ? rt.getValue("YM", 0) : stats.yCenterOfMass;
            double xRoi = rt.columnExists("X") ? rt.getValue("X", 0) : stats.xCentroid;
            double yRoi = rt.columnExists("Y") ? rt.getValue("Y", 0) : stats.yCentroid;
            double pw = cal.pixelWidth == 0 ? 1.0 : cal.pixelWidth;
            double ph = cal.pixelHeight == 0 ? 1.0 : cal.pixelHeight;
            Map<String, Object> values = new LinkedHashMap<>();
            values.put("areaPx", stats.pixelCount);
            values.put("areaUm2", stats.area);
            values.put("mean", stats.mean);
            values.put("stdDev", stats.stdDev);
            values.put("min", stats.min);
            values.put("max", stats.max);
            values.put("intDen", intDen);
            values.put("rawIntDen", rawIntDen);
            values.put("integratedDensity", intDen);
            values.put("sum", rawIntDen);
            Map<String, Object> centroid = new LinkedHashMap<>();
            centroid.put("x", xCM / pw);
            centroid.put("y", yCM / ph);
            centroid.put("unit", "pixel");
            centroid.put("xCalibrated", xCM);
            centroid.put("yCalibrated", yCM);
            centroid.put("calibratedUnit", cal.getUnit());
            values.put("centroid", centroid);
            Map<String, Object> roiCenter = new LinkedHashMap<>();
            roiCenter.put("x", xRoi / pw);
            roiCenter.put("y", yRoi / ph);
            roiCenter.put("unit", "pixel");
            roiCenter.put("xCalibrated", xRoi);
            roiCenter.put("yCalibrated", yRoi);
            values.put("roiCenter", roiCenter);
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("imageId", reqString(p, "imageId"));
            out.put("values", values);
            out.put("resultsTable", row);
            out.put("resultsTableColumns", columns);
            out.put("resultsTableRowString", rt.getRowAsString(0));
            out.put("calibration", calibrationMap(cal));
            out.put("rawPixelHash", rawPixelHash(imp));
            out.put("imagejVersion", IJ.getVersion());
            out.put("pixelCount", stats.pixelCount);
            out.put("width", imp.getWidth());
            out.put("height", imp.getHeight());
            out.put("bitDepth", imp.getBitDepth());
            out.put("roi", roiSummary(roi));
            return out;
        }
        if ("render_display".equals(method)) {
            ImagePlus imp = image(p);
            int w = imp.getWidth();
            int h = imp.getHeight();
            int bd = imp.getBitDepth();
            int outBit = optInt(p, "outputBitDepth", 8);
            if (outBit != 8 && outBit != 16) {
                throw new HelperError("unsupported_capability", "outputBitDepth must be 8 or 16",
                                      "unsupported_display_bit_depth");
            }
            double low = reqNumber(p, "windowLow");
            double high = reqNumber(p, "windowHigh");
            double brightness = optNumber(p, "brightness", 0.0);
            double contrast = optNumber(p, "contrast", 1.0);
            int rotation = optInt(p, "rotation", 0);
            if (rotation < 0) rotation = ((rotation % 360) + 360) % 360;
            if (rotation % 90 != 0 || !(rotation == 0 || rotation == 90 || rotation == 180 || rotation == 270)) {
                throw new HelperError("validation_failed", "rotation must be 0/90/180/270",
                                      "invalid_display_rotation");
            }
            double maxRaw = (1 << bd) - 1;
            if (low < 0 || high > maxRaw || !(low < high)) {
                throw new HelperError("validation_failed", "display window must satisfy 0 <= low < high <= max",
                                      "invalid_display_window");
            }
            if (brightness < -1.0 || brightness > 1.0) {
                throw new HelperError("validation_failed", "brightness must be in [-1, 1]",
                                      "invalid_brightness");
            }
            if (contrast < 0.1 || contrast > 4.0) {
                throw new HelperError("validation_failed", "contrast must be in [0.1, 4.0]",
                                      "invalid_contrast");
            }
            ImageProcessor ip = imp.getProcessor();
            int outMax = (1 << outBit) - 1;
            double span = high - low;
            byte[] bytes8 = outBit == 8 ? new byte[w * h] : null;
            short[] shorts16 = outBit == 16 ? new short[w * h] : null;
            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    double raw = ip.getPixelValue(x, y);
                    double norm = (raw - low) / span;
                    if (norm < 0.0) norm = 0.0;
                    if (norm > 1.0) norm = 1.0;
                    double adj = (norm - 0.5) * contrast + 0.5 + brightness;
                    if (adj < 0.0) adj = 0.0;
                    if (adj > 1.0) adj = 1.0;
                    int ov = (int) Math.floor(adj * outMax + 0.5);
                    if (outBit == 8) bytes8[y * w + x] = (byte) (ov & 0xff);
                    else shorts16[y * w + x] = (short) (ov & 0xffff);
                }
            }
            ImageProcessor disp;
            if (outBit == 8) disp = new ByteProcessor(w, h, bytes8, null);
            else disp = new ShortProcessor(w, h, shorts16, null);
            if (rotation == 90) disp = disp.rotateRight();
            else if (rotation == 180) { disp = disp.rotateRight(); disp = disp.rotateRight(); }
            else if (rotation == 270) disp = disp.rotateLeft();
            int dw = disp.getWidth();
            int dh = disp.getHeight();
            byte[] preview = new byte[dw * dh * (outBit == 8 ? 1 : 2)];
            int k = 0;
            for (int y = 0; y < dh; y++) {
                for (int x = 0; x < dw; x++) {
                    int v = disp.get(x, y) & (outBit == 8 ? 0xff : 0xffff);
                    if (outBit == 8) {
                        preview[k++] = (byte) v;
                    } else {
                        preview[k++] = (byte) ((v >> 8) & 0xff);
                        preview[k++] = (byte) (v & 0xff);
                    }
                }
            }
            String previewSha = sha256(preview);
            String previewPath = optString(p, "previewPath", "");
            if (!previewPath.isEmpty()) {
                File pf = new File(previewPath);
                File parent = pf.getParentFile();
                if (parent != null && !parent.isDirectory() && !parent.mkdirs()) {
                    throw new HelperError("internal_error", "cannot create preview directory",
                                          "preview_write_failed", new LinkedHashMap<>(), true,
                                          Arrays.asList("retry"));
                }
                try (FileOutputStream fos = new FileOutputStream(pf)) {
                    fos.write(preview);
                }
            }
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("imageId", reqString(p, "imageId"));
            out.put("width", dw);
            out.put("height", dh);
            out.put("sourceWidth", w);
            out.put("sourceHeight", h);
            out.put("sourceBitDepth", bd);
            out.put("outputBitDepth", outBit);
            out.put("displayHash", "sha256:" + previewSha);
            out.put("previewSha256", previewSha);
            out.put("previewPath", previewPath);
            out.put("previewBytes", preview.length);
            out.put("rawPixelHash", rawPixelHash(imp));
            out.put("windowLow", low);
            out.put("windowHigh", high);
            out.put("brightness", brightness);
            out.put("contrast", contrast);
            out.put("rotation", rotation);
            out.put("changedRawPixels", false);
            return out;
        }
        if ("threshold".equals(method)) {
            ImagePlus imp = image(p);
            double low = reqNumber(p, "low");
            double high = reqNumber(p, "high");
            if (low > high) {
                throw new HelperError("validation_failed", "threshold low must be <= high",
                                      "invalid_threshold");
            }
            ImageProcessor dup = imp.getProcessor().duplicate();
            dup.resetRoi();
            dup.setThreshold(low, high, ImageProcessor.NO_LUT_UPDATE);
            ImageProcessor mask = dup.createMask();
            if (mask == null) {
                throw new HelperError("unsupported_capability", "ImageJ could not create threshold mask",
                                      "threshold_mask_unsupported");
            }
            int inside = 0;
            int outside = 0;
            double sumIn = 0.0;
            double sumOut = 0.0;
            for (int y = 0; y < imp.getHeight(); y++) {
                for (int x = 0; x < imp.getWidth(); x++) {
                    double v = dup.getPixelValue(x, y);
                    if (mask.get(x, y) > 0) { inside++; sumIn += v; }
                    else { outside++; sumOut += v; }
                }
            }
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("imageId", reqString(p, "imageId"));
            out.put("low", low);
            out.put("high", high);
            out.put("insideCount", inside);
            out.put("outsideCount", outside);
            out.put("totalPixels", inside + outside);
            out.put("insideFraction", (inside + outside) == 0 ? 0.0 : (double) inside / (inside + outside));
            out.put("insideMean", inside == 0 ? null : sumIn / inside);
            out.put("outsideMean", outside == 0 ? null : sumOut / outside);
            out.put("rawPixelHash", rawPixelHash(imp));
            out.put("maskClass", mask.getClass().getName());
            return out;
        }
        if ("particle_analysis".equals(method)) {
            ImagePlus imp = image(p);
            double low = reqNumber(p, "low");
            double high = reqNumber(p, "high");
            double minSize = optNumber(p, "minSize", 0.0);
            double maxSize = optNumber(p, "maxSize", Double.POSITIVE_INFINITY);
            if (low > high) {
                throw new HelperError("validation_failed", "threshold low must be <= high",
                                      "invalid_threshold");
            }
            ImageProcessor dup = imp.getProcessor().duplicate();
            dup.resetRoi();
            dup.setThreshold(low, high, ImageProcessor.NO_LUT_UPDATE);
            ImageProcessor mask = dup.createMask();
            if (mask == null) {
                throw new HelperError("unsupported_capability", "ImageJ could not create threshold mask",
                                      "threshold_mask_unsupported");
            }
            int w = imp.getWidth();
            int h = imp.getHeight();
            byte[] bin = new byte[w * h];
            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    bin[y * w + x] = (byte) (mask.get(x, y) > 0 ? 255 : 0);
                }
            }
            ByteProcessor bp = new ByteProcessor(w, h, bin, null);
            bp.setThreshold(1, 255, ImageProcessor.NO_LUT_UPDATE);
            ImagePlus binImp = new ImagePlus("mask", bp);
            ResultsTable rt = new ResultsTable();
            int opts = ParticleAnalyzer.SHOW_NONE;
            ParticleAnalyzer pa = new ParticleAnalyzer(opts,
                    Measurements.AREA | Measurements.MEAN | Measurements.CENTROID,
                    rt, minSize, maxSize);
            boolean ok = pa.analyze(binImp);
            List<Map<String, Object>> particles = new ArrayList<>();
            double totalArea = 0.0;
            for (int i = 0; i < rt.size(); i++) {
                Map<String, Object> row = new LinkedHashMap<>();
                String[] hs = rt.getHeadings();
                for (String heading : hs) {
                    if (heading == null || heading.trim().isEmpty()) continue;
                    row.put(heading, rt.getValue(heading, i));
                }
                Object areaObj = row.get("Area");
                if (areaObj instanceof Number) totalArea += ((Number) areaObj).doubleValue();
                particles.add(row);
            }
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("imageId", reqString(p, "imageId"));
            out.put("ok", ok);
            out.put("particleCount", particles.size());
            out.put("particles", particles);
            out.put("totalAreaPx", totalArea);
            out.put("low", low);
            out.put("high", high);
            out.put("rawPixelHash", rawPixelHash(imp));
            out.put("resultsTableColumns", Arrays.asList(rt.getHeadings()));
            return out;
        }
        if ("save_image".equals(method)) {
            ImagePlus imp = image(p);
            String path = reqString(p, "path");
            String format = optString(p, "format", "tiff").toLowerCase();
            FileSaver saver = new FileSaver(imp);
            boolean ok;
            if ("png".equals(format)) ok = saver.saveAsPng(path);
            else ok = saver.saveAsTiff(path);
            if (!ok) {
                throw new HelperError("internal_error", "ImageJ FileSaver could not save image",
                                      "image_save_failed", new LinkedHashMap<>(), true,
                                      Arrays.asList("retry"));
            }
            File f = new File(path);
            Map<String, Object> out = new LinkedHashMap<>();
            out.put("imageId", reqString(p, "imageId"));
            out.put("path", path);
            out.put("format", format);
            out.put("bytes", f.length());
            return out;
        }
        throw new HelperError("unsupported_operation", "unsupported helper method: " + method,
                              "unsupported_operation", new LinkedHashMap<>(), false,
                              Arrays.asList("reselect"));
    }

    static Map<String, Object> roiSummary(Roi roi) {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("class", roi.getClass().getName());
        out.put("boundsX", roi.getBounds().x);
        out.put("boundsY", roi.getBounds().y);
        out.put("boundsWidth", roi.getBounds().width);
        out.put("boundsHeight", roi.getBounds().height);
        out.put("type", roi.getTypeAsString());
        return out;
    }

    public static void main(String[] args) throws Exception {
        PROTOCOL = System.out;
        System.setOut(System.err);
        System.setProperty("java.awt.headless", "true");
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        String line;
        while ((line = in.readLine()) != null) {
            line = line.trim();
            if (line.isEmpty()) continue;
            Object id = null;
            try {
                Object parsed = MiniJson.parse(line);
                Map<String, Object> req = params(parsed);
                id = req.get("id");
                String method = req.get("method") instanceof String ? (String) req.get("method") : "";
                Map<String, Object> params = params(req.get("params"));
                Object result = dispatch(method, params);
                Map<String, Object> resp = new LinkedHashMap<>();
                resp.put("id", id);
                resp.put("ok", true);
                resp.put("result", result);
                PROTOCOL.println(MiniJson.stringify(resp));
                PROTOCOL.flush();
            } catch (HelperError e) {
                Map<String, Object> err = new LinkedHashMap<>();
                err.put("code", e.code);
                err.put("message", e.getMessage());
                err.put("reason", e.reason);
                err.put("details", e.details);
                err.put("recoverable", e.recoverable);
                err.put("actions", e.actions);
                Map<String, Object> resp = new LinkedHashMap<>();
                resp.put("id", id);
                resp.put("ok", false);
                resp.put("error", err);
                PROTOCOL.println(MiniJson.stringify(resp));
                PROTOCOL.flush();
            } catch (Throwable t) {
                Map<String, Object> err = new LinkedHashMap<>();
                err.put("code", "internal_error");
                err.put("message", "image helper failed: " + t.getClass().getName() + ": " + t.getMessage());
                err.put("reason", "helper_exception");
                err.put("details", new LinkedHashMap<>());
                err.put("recoverable", true);
                err.put("actions", Arrays.asList("retry"));
                Map<String, Object> resp = new LinkedHashMap<>();
                resp.put("id", id);
                resp.put("ok", false);
                resp.put("error", err);
                PROTOCOL.println(MiniJson.stringify(resp));
                PROTOCOL.flush();
            }
        }
    }
}
