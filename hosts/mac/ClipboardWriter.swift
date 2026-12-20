import AppKit
import Foundation

/// Writes true vector (PDF + SVG + PNG, no TIFF) or crisp bitmap (PNG + TIFF, no PDF)
/// payloads into an injectable NSPasteboard so automated tests can isolate via
/// NSPasteboard.withUniqueName() without touching NSPasteboard.general.
enum LabArchiveClipboardWriter {
    static let svgPasteboardType = NSPasteboard.PasteboardType("public.svg-image")
    private static let pngMagic = Data([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])

    private static let crcTable: [UInt32] = (0..<256).map { i in
        var c = UInt32(i)
        for _ in 0..<8 {
            c = (c & 1) != 0 ? (0xEDB88320 ^ (c >> 1)) : (c >> 1)
        }
        return c
    }

    private static func crc32(_ bytes: Data) -> UInt32 {
        var c: UInt32 = 0xFFFFFFFF
        for b in bytes {
            c = crcTable[Int((c ^ UInt32(b)) & 0xFF)] ^ (c >> 8)
        }
        return c ^ 0xFFFFFFFF
    }

    private static func bigEndianUInt32(_ value: UInt32) -> Data {
        var be = value.bigEndian
        return Data(bytes: &be, count: 4)
    }

    private static func makeChunk(type: String, payload: Data) -> Data {
        let typeData = Data(type.utf8)
        var crcInput = Data()
        crcInput.append(typeData)
        crcInput.append(payload)
        var chunk = Data()
        chunk.append(bigEndianUInt32(UInt32(payload.count)))
        chunk.append(typeData)
        chunk.append(payload)
        chunk.append(bigEndianUInt32(crc32(crcInput)))
        return chunk
    }

    /// Injects or replaces the PNG pHYs chunk to reflect exact physical DPI.
    static func ensurePngPhysDpi(_ pngData: Data, dpi: Int) -> Data {
        guard pngData.count >= 12, pngData.prefix(8) == pngMagic else {
            return pngData
        }
        let safeDpi = max(72, min(1200, dpi))
        let ppm = UInt32(max(1, Int((Double(safeDpi) / 0.0254).rounded())))
        var physPayload = Data()
        physPayload.append(bigEndianUInt32(ppm))
        physPayload.append(bigEndianUInt32(ppm))
        physPayload.append(UInt8(1)) // pixels per meter
        let physChunk = makeChunk(type: "pHYs", payload: physPayload)

        let bytes = [UInt8](pngData)
        var out = Data(bytes[0..<8])
        var pos = 8
        var inserted = false
        while pos + 8 <= bytes.count {
            let len = (Int(bytes[pos]) << 24) | (Int(bytes[pos + 1]) << 16) |
                (Int(bytes[pos + 2]) << 8) | Int(bytes[pos + 3])
            let end = pos + 12 + len
            if len < 0 || end > bytes.count {
                out.append(contentsOf: bytes[pos..<bytes.count])
                break
            }
            let ctype = String(bytes: bytes[(pos + 4)..<(pos + 8)], encoding: .ascii) ?? ""
            if ctype == "pHYs" {
                if !inserted {
                    out.append(physChunk)
                    inserted = true
                }
            } else {
                out.append(contentsOf: bytes[pos..<end])
                if ctype == "IHDR" && !inserted {
                    out.append(physChunk)
                    inserted = true
                }
            }
            pos = end
        }
        return out
    }

    /// Writes either vector ([com.adobe.pdf, public.svg-image, public.png])
    /// or bitmap ([public.png, public.tiff]) onto the supplied pasteboard.
    static func write(
        to pasteboard: NSPasteboard,
        mode: String,
        pdfData: Data?,
        svgText: String?,
        pngData: Data?,
        dpi: Int
    ) -> (ok: Bool, types: [String]) {
        let item = NSPasteboardItem()
        var written: [String] = []
        let cleanDpi = dpi >= 450 ? 600 : 300
        let dpiPng = pngData.map { ensurePngPhysDpi($0, dpi: cleanDpi) }

        if mode == "vector" {
            // Order matters: Adobe Illustrator macOS prefers com.adobe.pdf (editable vector).
            // Intentionally do NOT write TIFF so raster-eager apps cannot shadow PDF.
            if let pdf = pdfData, pdf.count >= 5, pdf.prefix(5) == Data("%PDF-".utf8) {
                if item.setData(pdf, forType: .pdf) {
                    written.append(NSPasteboard.PasteboardType.pdf.rawValue)
                }
            }
            if let svg = svgText?.trimmingCharacters(in: .whitespacesAndNewlines), !svg.isEmpty,
               let svgData = svg.data(using: .utf8) {
                if item.setData(svgData, forType: svgPasteboardType) {
                    written.append(svgPasteboardType.rawValue)
                }
            }
            if let png = dpiPng, png.prefix(8) == pngMagic {
                if item.setData(png, forType: .png) {
                    written.append(NSPasteboard.PasteboardType.png.rawValue)
                }
            }
        } else {
            // Bitmap mode: PNG + TIFF with real pHYs DPI, NO PDF so PPT/Word lock fonts precisely.
            if let png = dpiPng, png.prefix(8) == pngMagic {
                if item.setData(png, forType: .png) {
                    written.append(NSPasteboard.PasteboardType.png.rawValue)
                }
                if let image = NSImage(data: png), let tiff = image.tiffRepresentation {
                    if item.setData(tiff, forType: .tiff) {
                        written.append(NSPasteboard.PasteboardType.tiff.rawValue)
                    }
                }
            }
        }

        let primary: NSPasteboard.PasteboardType = mode == "vector" ? .pdf : .png
        guard ["vector", "bitmap"].contains(mode), written.contains(primary.rawValue),
              let expected = item.data(forType: primary), !expected.isEmpty else {
            return (false, [])
        }
        pasteboard.clearContents()
        let ok = pasteboard.writeObjects([item]) && pasteboard.data(forType: primary) == expected
        return (ok, ok ? written : [])
    }
}
