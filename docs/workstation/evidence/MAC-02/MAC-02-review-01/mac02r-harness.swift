// MAC-02-review-01 隔离剪贴板 harness（验收员自写）。
// 与恢复副本的 mac/*.swift 一起编译（-D LAB_DESK_ROOM 仅去掉 @main 入口），
// 所有「写入」断言都实际经过应用接口 OfficeImageClipboard.write（mac/SlideClickPreview.swift），
// 读取侧统一用系统 NSPasteboard API 读回同一命名板。
// 全程只使用本 harness 自建的唯一命名板 labarchive.mac02r.<UUID>，
// 不创建、不读取、不写入、不清空通用剪贴板。
// 用法: mac02r-harness <数据目录> <all|R1|R2|R3|R4|R5|R6|R7|R8>
import AppKit
import CryptoKit
import Foundation
import ImageIO

var mac02r_failures = 0
var mac02r_total = 0

func mac02r_check(_ case_: String, _ label: String, _ ok: Bool) {
    mac02r_total += 1
    if !ok { mac02r_failures += 1 }
    print("\(ok ? "PASS" : "FAIL") [\(case_)] \(label)")
}

func mac02r_sha(_ data: Data) -> String {
    SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
}

struct Mac02rBitmap {
    let width: Int
    let height: Int
    let bitsPerComponent: Int
    let bitsPerPixel: Int
    let bytesPerRow: Int
    let alpha: String
    let raw: Data
    var rawSha: String { mac02r_sha(raw) }
    var summary: String {
        "w=\(width) h=\(height) bpc=\(bitsPerComponent) bpp=\(bitsPerPixel) rowBytes=\(bytesPerRow) alpha=\(alpha) rawBytes=\(raw.count) rawSha=\(rawSha)"
    }
}

func mac02r_bitmap(_ data: Data) -> Mac02rBitmap? {
    guard let src = CGImageSourceCreateWithData(data as CFData, nil),
          let image = CGImageSourceCreateImageAtIndex(src, 0, nil),
          let provider = image.dataProvider,
          let raw = provider.data as Data? else { return nil }
    let alpha: String
    switch image.alphaInfo {
    case .none: alpha = "none"
    case .first: alpha = "first"
    case .last: alpha = "last"
    case .premultipliedFirst: alpha = "premultipliedFirst"
    case .premultipliedLast: alpha = "premultipliedLast"
    case .noneSkipLast: alpha = "noneSkipLast"
    case .noneSkipFirst: alpha = "noneSkipFirst"
    case .alphaOnly: alpha = "alphaOnly"
    default: alpha = "other(\(image.alphaInfo.rawValue))"
    }
    return Mac02rBitmap(width: image.width, height: image.height,
                        bitsPerComponent: image.bitsPerComponent,
                        bitsPerPixel: image.bitsPerPixel,
                        bytesPerRow: image.bytesPerRow,
                        alpha: alpha, raw: raw)
}

func mac02r_newBoard(_ tag: String) -> NSPasteboard {
    let name = "labarchive.mac02r.\(tag).\(UUID().uuidString)"
    let board = NSPasteboard(name: .init(name))
    print("  board=\(name) isGeneral=\(board.name.rawValue == NSPasteboard.Name.general.rawValue) initChangeCount=\(board.changeCount) initTypes=\(board.types?.map { $0.rawValue }.sorted() ?? [])")
    return board
}

func mac02r_types(_ board: NSPasteboard) -> [String] {
    board.types?.map { $0.rawValue }.sorted() ?? []
}

@main
struct Mac02rHarness {
    @MainActor static func main() {
        let args = CommandLine.arguments
        guard args.count >= 3 else {
            fputs("usage: mac02r-harness <dataDir> <all|R1..R8>\n", stderr)
            exit(64)
        }
        let dir = URL(fileURLWithPath: args[1], isDirectory: true)
        let mode = args[2]
        func load(_ name: String) -> Data {
            guard let d = FileManager.default.contents(atPath: dir.appendingPathComponent(name).path) else {
                fputs("缺少夹具 \(name)\n", stderr)
                exit(66)
            }
            return d
        }
        let pngA = load("rev-A.png")
        let pngB = load("rev-B.png")
        let pngC = load("rev-C.png")
        let pngAlpha = load("rev-alpha.png")
        let tiff = load("source.tiff")
        let jpeg = load("source.jpg")
        let invalidEmpty = load("invalid-empty.bin")
        let invalidText = load("invalid-text.bin")
        let invalidRandom = load("invalid-random.bin")
        let invalidZip = load("invalid-zip.bin")

        let cases = ["R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "R9"]
        let run: [String]
        if mode == "all" { run = cases } else if cases.contains(mode) { run = [mode] } else {
            fputs("未知用例 \(mode)\n", stderr)
            exit(64)
        }

        for c in run {
            print("== \(c) ==")
            switch c {
            case "R1":
                print("  写入路径: OfficeImageClipboard.write（应用接口）")
                let board = mac02r_newBoard("r1")
                let wrote = OfficeImageClipboard.write(pngA, to: board)
                mac02r_check(c, "write 返回 true", wrote)
                let types = mac02r_types(board)
                mac02r_check(c, "板上可读类型含 public.png", types.contains("public.png"))
                print("  readable-types=\(types)")
                let back = board.data(forType: .png)
                mac02r_check(c, "回读非空", back != nil)
                guard let back else { break }
                mac02r_check(c, "回读字节长度等于源（\(pngA.count)）", back.count == pngA.count)
                mac02r_check(c, "回读 SHA-256 等于源（\(mac02r_sha(pngA))）", mac02r_sha(back) == mac02r_sha(pngA))
                mac02r_check(c, "回读逐字节等于源", back == pngA)
                mac02r_check(c, "回读不等于另一张 PNG B", back != pngB)
                let srcBmp = mac02r_bitmap(pngA)
                let backBmp = mac02r_bitmap(back)
                mac02r_check(c, "源可解码", srcBmp != nil)
                mac02r_check(c, "回读可解码", backBmp != nil)
                if let srcBmp, let backBmp {
                    print("  source-bitmap=\(srcBmp.summary)")
                    print("  readback-bitmap=\(backBmp.summary)")
                    mac02r_check(c, "解码尺寸为 64x48", backBmp.width == 64 && backBmp.height == 48)
                    mac02r_check(c, "解码尺寸与源一致", backBmp.width == srcBmp.width && backBmp.height == srcBmp.height)
                    mac02r_check(c, "原始像素字节长度一致（\(srcBmp.raw.count)）", backBmp.raw.count == srcBmp.raw.count)
                    mac02r_check(c, "原始像素逐字节一致", backBmp.raw == srcBmp.raw)
                    mac02r_check(c, "alpha 语义与源一致（\(srcBmp.alpha)）", backBmp.alpha == srcBmp.alpha)
                }
                board.releaseGlobally()
                print("  released=yes")

            case "R2":
                print("  写入路径: OfficeImageClipboard.write（应用接口）")
                let board = mac02r_newBoard("r2")
                let wrote = OfficeImageClipboard.write(pngAlpha, to: board)
                mac02r_check(c, "write 返回 true", wrote)
                let back = board.data(forType: .png)
                mac02r_check(c, "回读非空", back != nil)
                guard let back else { break }
                mac02r_check(c, "回读字节长度等于源（\(pngAlpha.count)）", back.count == pngAlpha.count)
                mac02r_check(c, "回读 SHA-256 等于源（\(mac02r_sha(pngAlpha))）", mac02r_sha(back) == mac02r_sha(pngAlpha))
                mac02r_check(c, "回读逐字节等于源", back == pngAlpha)
                let srcBmp = mac02r_bitmap(pngAlpha)
                let backBmp = mac02r_bitmap(back)
                mac02r_check(c, "回读可解码", backBmp != nil)
                if let srcBmp, let backBmp {
                    print("  source-bitmap=\(srcBmp.summary)")
                    print("  readback-bitmap=\(backBmp.summary)")
                    mac02r_check(c, "解码尺寸为 16x16", backBmp.width == 16 && backBmp.height == 16)
                    mac02r_check(c, "保留透明通道（alpha 为 last 或 premultipliedLast）",
                                 backBmp.alpha == "last" || backBmp.alpha == "premultipliedLast")
                    mac02r_check(c, "alpha 语义与源一致", backBmp.alpha == srcBmp.alpha)
                    mac02r_check(c, "原始像素逐字节一致", backBmp.raw == srcBmp.raw)
                    mac02r_check(c, "原始像素含非 255 alpha（确实带透明）",
                                 backBmp.raw.enumerated().contains { $0.offset % 4 == 3 && $0.element != 255 })
                }
                board.releaseGlobally()
                print("  released=yes")

            case "R3":
                print("  写入路径: OfficeImageClipboard.write（应用接口），同一命名板两次写入")
                let board = mac02r_newBoard("r3")
                let w1 = OfficeImageClipboard.write(pngA, to: board)
                let cc1 = board.changeCount
                let back1 = board.data(forType: .png)
                mac02r_check(c, "第一次写入 A 返回 true", w1)
                mac02r_check(c, "第一次回读等于 A", back1 == pngA)
                let w2 = OfficeImageClipboard.write(pngB, to: board)
                let cc2 = board.changeCount
                let back2 = board.data(forType: .png)
                mac02r_check(c, "第二次写入 B 返回 true", w2)
                mac02r_check(c, "changeCount 递增（\(cc1) -> \(cc2)）", cc2 > cc1)
                mac02r_check(c, "第二次回读非空", back2 != nil)
                guard let back2 else { break }
                mac02r_check(c, "第二次回读等于 B", back2 == pngB)
                mac02r_check(c, "第二次回读不等于 A（无旧图残留）", back2 != pngA)
                mac02r_check(c, "第二次回读 SHA-256 等于 B（\(mac02r_sha(pngB))）", mac02r_sha(back2) == mac02r_sha(pngB))
                let bmpA = mac02r_bitmap(pngA), bmpB = mac02r_bitmap(pngB), bmp2 = mac02r_bitmap(back2)
                if let bmpA, let bmpB, let bmp2 {
                    print("  A-bitmap=\(bmpA.summary)")
                    print("  B-bitmap=\(bmpB.summary)")
                    print("  readback2-bitmap=\(bmp2.summary)")
                    mac02r_check(c, "第二次回读解码尺寸为 B 的 96x32", bmp2.width == 96 && bmp2.height == 32)
                    mac02r_check(c, "第二次回读原始像素等于 B", bmp2.raw == bmpB.raw)
                    mac02r_check(c, "第二次回读原始像素不等于 A", bmp2.raw != bmpA.raw)
                }
                board.releaseGlobally()
                print("  released=yes")

            case "R4":
                print("  写入路径: OfficeImageClipboard.write（应用接口），空输入")
                let board = mac02r_newBoard("r4")
                let pre = OfficeImageClipboard.write(pngA, to: board)
                let ccBefore = board.changeCount
                let typesBefore = mac02r_types(board)
                mac02r_check(c, "预置写入 A 返回 true", pre)
                let ok = OfficeImageClipboard.write(invalidEmpty, to: board)
                mac02r_check(c, "空输入 write 返回 false（不谎报成功）", ok == false)
                mac02r_check(c, "空输入未改变 changeCount（\(ccBefore)）", board.changeCount == ccBefore)
                mac02r_check(c, "空输入后板上类型不变 \(typesBefore)", mac02r_types(board) == typesBefore)
                mac02r_check(c, "空输入后板上仍为 A（未被清空或写入空数据）", board.data(forType: .png) == pngA)
                board.releaseGlobally()
                print("  released=yes")

            case "R5":
                print("  写入路径: OfficeImageClipboard.write（应用接口），三种无效输入")
                let board = mac02r_newBoard("r5")
                let pre = OfficeImageClipboard.write(pngA, to: board)
                let ccBefore = board.changeCount
                let typesBefore = mac02r_types(board)
                mac02r_check(c, "预置写入 A 返回 true", pre)
                for (label, data) in [("UTF-8 文本", invalidText), ("伪随机 512 字节", invalidRandom), ("ZIP 文件头", invalidZip)] {
                    let ok = OfficeImageClipboard.write(data, to: board)
                    mac02r_check(c, "\(label) write 返回 false（不谎报成功）", ok == false)
                    mac02r_check(c, "\(label) 未改变 changeCount", board.changeCount == ccBefore)
                    mac02r_check(c, "\(label) 未新增类型", mac02r_types(board) == typesBefore)
                    mac02r_check(c, "\(label) 板上仍为 A", board.data(forType: .png) == pngA)
                }
                board.releaseGlobally()
                print("  released=yes")

            case "R6":
                print("  写入路径: OfficeImageClipboard.write（应用接口），第二、第三命名板干扰")
                let boardA = mac02r_newBoard("r6a")
                let boardB = mac02r_newBoard("r6b")
                let boardC = mac02r_newBoard("r6c")
                mac02r_check(c, "三个板名互不相同", boardA.name.rawValue != boardB.name.rawValue && boardB.name.rawValue != boardC.name.rawValue && boardA.name.rawValue != boardC.name.rawValue)
                mac02r_check(c, "写入 A 到板 A 返回 true", OfficeImageClipboard.write(pngA, to: boardA))
                let ccA1 = boardA.changeCount
                mac02r_check(c, "写入 B 到板 B 返回 true", OfficeImageClipboard.write(pngB, to: boardB))
                mac02r_check(c, "板 B 写入后板 A 的 changeCount 未变（\(ccA1)）", boardA.changeCount == ccA1)
                mac02r_check(c, "板 A 仍为 A", boardA.data(forType: .png) == pngA)
                mac02r_check(c, "板 B 为 B", boardB.data(forType: .png) == pngB)
                mac02r_check(c, "板 A 与板 B 内容不同", boardA.data(forType: .png) != boardB.data(forType: .png))
                mac02r_check(c, "板 B 替换为 C 返回 true", OfficeImageClipboard.write(pngC, to: boardB))
                mac02r_check(c, "板 B 替换后板 A 的 changeCount 仍未变", boardA.changeCount == ccA1)
                mac02r_check(c, "板 B 替换后板 A 仍为 A", boardA.data(forType: .png) == pngA)
                mac02r_check(c, "板 B 现为 C", boardB.data(forType: .png) == pngC)
                mac02r_check(c, "写入 A 到板 C 返回 true", OfficeImageClipboard.write(pngA, to: boardC))
                mac02r_check(c, "板 C 写入后板 A 仍为 A", boardA.data(forType: .png) == pngA)
                mac02r_check(c, "板 C 写入后板 B 仍为 C", boardB.data(forType: .png) == pngC)
                mac02r_check(c, "板 A 的 changeCount 仍未变", boardA.changeCount == ccA1)
                boardA.releaseGlobally(); boardB.releaseGlobally(); boardC.releaseGlobally()
                print("  released=yes（三块）")

            case "R7":
                print("  写入路径: OfficeImageClipboard.write（应用接口），非 PNG 源")
                for (label, data) in [("TIFF", tiff), ("JPEG", jpeg)] {
                    let board = mac02r_newBoard("r7-\(label.lowercased())")
                    let ok = OfficeImageClipboard.write(data, to: board)
                    mac02r_check(c, "\(label) write 返回 true", ok)
                    let types = mac02r_types(board)
                    print("  \(label) readable-types=\(types)")
                    let sourceType = label == "TIFF" ? "public.tiff" : "public.jpeg"
                    let rawBack = board.data(forType: .init(sourceType))
                    mac02r_check(c, "\(label) 源类型 \(sourceType) 原字节回读", rawBack == data)
                    let pngBack = board.data(forType: .png)
                    mac02r_check(c, "\(label) 板上另有 public.png 表示", pngBack != nil)
                    if let pngBack {
                        mac02r_check(c, "\(label) 附加 public.png 可解码", mac02r_bitmap(pngBack) != nil)
                        print("  \(label) attached-png-bytes=\(pngBack.count) sha=\(mac02r_sha(pngBack))")
                    }
                    board.releaseGlobally()
                    print("  released=yes")
                }

            case "R8":
                print("  回收验证：本 harness 自建命名板释放后同名板应为空")
                let name = "labarchive.mac02r.r8.\(UUID().uuidString)"
                let board = NSPasteboard(name: .init(name))
                print("  board=\(name) isGeneral=\(board.name.rawValue == NSPasteboard.Name.general.rawValue)")
                mac02r_check(c, "写入 A 返回 true", OfficeImageClipboard.write(pngA, to: board))
                mac02r_check(c, "释放前回读等于 A", board.data(forType: .png) == pngA)
                board.releaseGlobally()
                let again = NSPasteboard(name: .init(name))
                mac02r_check(c, "释放后同名板可读类型为空", mac02r_types(again).isEmpty)
                mac02r_check(c, "释放后同名板读不到 public.png", again.data(forType: .png) == nil)
                again.releaseGlobally()
                print("  released=yes")

            case "R9":
                print("  观察用例：截断 PNG（损坏的受支持格式，不属本卡必过断言，仅记录事实）")
                let truncated = Data(pngA.prefix(pngA.count / 4))
                let board = mac02r_newBoard("r9")
                let ok = OfficeImageClipboard.write(truncated, to: board)
                print("  truncated-bytes=\(truncated.count) sha=\(mac02r_sha(truncated))")
                print("  write-returned=\(ok)")
                let back = board.data(forType: .png)
                print("  readback-bytes=\(back?.count ?? -1) readback-sha=\(back.map(mac02r_sha) ?? "nil")")
                print("  readback-equals-written=\(back == truncated)")
                print("  readback-decodable=\(back.flatMap { mac02r_bitmap($0) } != nil)")
                mac02r_check(c, "若返回 true，则板上字节与写入字节一致（写入不篡改数据）",
                             ok == false || back == truncated)
                board.releaseGlobally()
                print("  released=yes")

            default:
                break
            }
        }

        print("TOTAL assertions=\(mac02r_total) failures=\(mac02r_failures)")
        exit(mac02r_failures == 0 ? 0 : 2)
    }
}
