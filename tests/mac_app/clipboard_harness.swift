import AppKit
import Foundation

/// Isolated macOS NSPasteboard verification harness for MAC-APP-13.
/// Uses NSPasteboard.withUniqueName() so NSPasteboard.general is NEVER touched.
@main
enum ClipboardHarness {
    static func fail(_ message: String) -> Never {
        FileHandle.standardError.write(Data(("CLIPBOARD_HARNESS_FAIL: " + message + "\n").utf8))
        exit(1)
    }

    static func makeTinyPng() -> Data {
        let rep = NSBitmapImageRep(
            bitmapDataPlanes: nil,
            pixelsWide: 8,
            pixelsHigh: 8,
            bitsPerSample: 8,
            samplesPerPixel: 4,
            hasAlpha: true,
            isPlanar: false,
            colorSpaceName: .deviceRGB,
            bytesPerRow: 0,
            bitsPerPixel: 0
        )!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
        NSColor.white.setFill()
        NSBezierPath.fill(NSRect(x: 0, y: 0, width: 8, height: 8))
        NSColor.systemBlue.setFill()
        NSBezierPath.fill(NSRect(x: 2, y: 2, width: 4, height: 4))
        NSGraphicsContext.restoreGraphicsState()
        guard let png = rep.representation(using: .png, properties: [:]) else {
            fail("cannot synthesize tiny PNG")
        }
        return png
    }

    static func readPhysPpm(_ png: Data) -> UInt32? {
        let bytes = [UInt8](png)
        var pos = 8
        while pos + 8 <= bytes.count {
            let len = (Int(bytes[pos]) << 24) | (Int(bytes[pos + 1]) << 16) |
                (Int(bytes[pos + 2]) << 8) | Int(bytes[pos + 3])
            let end = pos + 12 + len
            if len < 0 || end > bytes.count { break }
            let ctype = String(bytes: bytes[(pos + 4)..<(pos + 8)], encoding: .ascii) ?? ""
            if ctype == "pHYs" && len == 9 {
                let x = (UInt32(bytes[pos + 8]) << 24) | (UInt32(bytes[pos + 9]) << 16) |
                    (UInt32(bytes[pos + 10]) << 8) | UInt32(bytes[pos + 11])
                return x
            }
            pos = end
        }
        return nil
    }

    static func main() {
        let pb = NSPasteboard.withUniqueName()
        defer { pb.releaseGlobally() }

        let pdf = Data("%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n".utf8)
        let svg = "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 100 60\"><rect width=\"100\" height=\"60\" fill=\"#fff\"/></svg>"
        let png = makeTinyPng()
        let pngMagic = Data([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])

        // 1. Vector mode: MUST contain [com.adobe.pdf, public.svg-image, public.png] and NO public.tiff!
        let vr = LabArchiveClipboardWriter.write(
            to: pb, mode: "vector", pdfData: pdf, svgText: svg, pngData: png, dpi: 300
        )
        guard vr.ok else { fail("vector write returned false") }
        guard let vItem = pb.pasteboardItems?.first else { fail("vector pasteboard empty") }
        let vTypes = vItem.types.map { $0.rawValue }
        guard vTypes.contains(NSPasteboard.PasteboardType.pdf.rawValue) else { fail("vector missing com.adobe.pdf: \(vTypes)") }
        guard vTypes.contains("public.svg-image") else { fail("vector missing public.svg-image: \(vTypes)") }
        guard vTypes.contains(NSPasteboard.PasteboardType.png.rawValue) else { fail("vector missing public.png: \(vTypes)") }
        guard !vTypes.contains(NSPasteboard.PasteboardType.tiff.rawValue) else { fail("vector MUST NOT contain public.tiff: \(vTypes)") }
        guard let vPdf = vItem.data(forType: .pdf), vPdf.prefix(5) == Data("%PDF-".utf8) else { fail("vector PDF header invalid") }
        guard let vSvg = vItem.data(forType: LabArchiveClipboardWriter.svgPasteboardType),
              let vSvgStr = String(data: vSvg, encoding: .utf8), vSvgStr.hasPrefix("<svg") else { fail("vector SVG header invalid") }
        guard let vPng = vItem.data(forType: .png), vPng.prefix(8) == pngMagic else { fail("vector PNG header invalid") }
        guard let vPpm = readPhysPpm(vPng), vPpm >= 11800 && vPpm <= 11820 else { fail("vector PNG missing 300 DPI pHYs") }

        // 2. Bitmap mode (600 DPI): MUST contain [public.png, public.tiff] with real pHYs DPI and NO com.adobe.pdf!
        let br = LabArchiveClipboardWriter.write(
            to: pb, mode: "bitmap", pdfData: nil, svgText: nil, pngData: png, dpi: 600
        )
        guard br.ok else { fail("bitmap write returned false") }
        guard let bItem = pb.pasteboardItems?.first else { fail("bitmap pasteboard empty") }
        let bTypes = bItem.types.map { $0.rawValue }
        guard bTypes.contains(NSPasteboard.PasteboardType.png.rawValue) else { fail("bitmap missing public.png: \(bTypes)") }
        guard bTypes.contains(NSPasteboard.PasteboardType.tiff.rawValue) else { fail("bitmap missing public.tiff: \(bTypes)") }
        guard !bTypes.contains(NSPasteboard.PasteboardType.pdf.rawValue) else { fail("bitmap MUST NOT contain com.adobe.pdf: \(bTypes)") }
        guard let bPng = bItem.data(forType: .png), bPng.prefix(8) == pngMagic else { fail("bitmap PNG header invalid") }
        guard let bPpm = readPhysPpm(bPng), bPpm >= 23610 && bPpm <= 23635 else { fail("bitmap PNG missing 600 DPI pHYs") }

        let previous = pb.changeCount
        for mode in ["vector", "bitmap"] {
            let invalid = LabArchiveClipboardWriter.write(to: pb, mode: mode, pdfData: nil,
                svgText: svg, pngData: mode == "vector" ? png : nil, dpi: 300)
            guard !invalid.ok, pb.changeCount == previous else { fail("missing primary format accepted") }
        }
        let result: [String: Any] = [
            "missingPrimaryRejected": true,
            "result": "PASS",
            "isolated": true,
            "vectorTypes": vTypes,
            "vectorHasTiff": false,
            "vector300Ppm": vPpm,
            "bitmapTypes": bTypes,
            "bitmapHasPdf": false,
            "bitmap600Ppm": bPpm
        ]
        let out = try! JSONSerialization.data(withJSONObject: result, options: [])
        print(String(data: out, encoding: .utf8)!)
    }
}
