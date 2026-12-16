// MAC-01-build-01 隔离保存路径 harness（不属于应用源码，不修改任何正式源文件）。
// 与 Classic 相同的 mac/*.swift 一起编译（-D LAB_DESK_ROOM 去掉 @main App 入口），
// 因此全部断言实际经过 mac/OriginalSave.swift 的 ArchiveOriginalSave.run / openSnapshot /
// availableBackupDirectory 原应用保存路径，而不是复写一份写入逻辑。
//
// 用法：
//   swiftc -parse-as-library -swift-version 5 -O -D LAB_DESK_ROOM \
//          -sdk "$(xcrun --sdk macosx --show-sdk-path)" -target arm64-apple-macos13.0 \
//          <mac/*.swift> mac01-save-harness.swift -o mac01-save-harness
//   TMPDIR=<隔离目录>/ ./mac01-save-harness <隔离基目录> [C1|C2|C3|C4|C5|C6|C7|all]
//
// 只使用合成数据；每个用例在自己的子目录内自建夹具，拒绝非空目录；
// 不读用户实验目录、不用系统剪贴板、不改用户真实目录权限（只 chmod 本 harness 自建的临时文件）。
//
// 退出码：0 = 全部所选用例断言通过；2 = 有断言失败或 harness 自身出错。
import Foundation
import CryptoKit

@main struct Mac01SaveProbe {
    static var totalAsserts = 0
    static var totalFailed = 0
    static var caseAsserts = 0
    static var caseFailed = 0

    // MARK: 工具
    static func sha(_ d: Data) -> String {
        SHA256.hash(data: d).map { String(format: "%02x", $0) }.joined()
    }
    static func sha(_ url: URL) -> String {
        guard let d = try? Data(contentsOf: url) else { return "unreadable" }
        return sha(d)
    }
    static func listing(_ dir: URL) -> [String] {
        ((try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? []).sorted()
    }
    static func mode(_ url: URL) -> String {
        var info = stat()
        guard lstat(url.path, &info) == 0 else { return "none" }
        return String(format: "%04o", info.st_mode & 0o7777)
    }
    static func check(_ ok: Bool, _ what: String, _ detail: String = "") {
        caseAsserts += 1; totalAsserts += 1
        if ok { print("  assert[\(caseAsserts)] PASS \(what) \(detail)") }
        else { caseFailed += 1; totalFailed += 1; print("  assert[\(caseAsserts)] FAIL \(what) \(detail)") }
    }
    static func begin(_ id: String, policy: String, input: String, call: String, expect: String) {
        caseAsserts = 0; caseFailed = 0
        print("CASE \(id) policy=\(policy)")
        print("  input: \(input)")
        print("  call: \(call)")
        print("  expect: \(expect)")
    }
    static func end(_ id: String) {
        print("  result: \(caseFailed == 0 ? "PASS" : "FAIL") (\(caseAsserts - caseFailed)/\(caseAsserts) assertions) case=\(id)")
    }
    static func noStage(_ dir: URL) -> Bool {
        listing(dir).allSatisfy { !$0.hasPrefix(".labarchive-save-") && !$0.hasPrefix(".labarchive-new-") }
    }
    // FileManager.default.temporaryDirectory 使用每用户临时目录，不遵循 TMPDIR。
    // 因此这里只比较「本次进程开始后新出现」的私有工作目录，不把用户既有残留算作本用例失败。
    static var baselineWorkDirs: Set<String> = []
    static func workDirs() -> [String] {
        listing(FileManager.default.temporaryDirectory)
            .filter { $0.hasPrefix("LabArchive-edit-") || $0.hasPrefix("LabArchive-copy-") }
    }
    static func newWorkDirs() -> [String] {
        workDirs().filter { !baselineWorkDirs.contains($0) }
    }
    static func noNewWorkDirs() -> Bool { newWorkDirs().isEmpty }

    struct Fixtures {
        let root: URL, jia: URL, yi: URL, outside: URL
        let target: URL, twin: URL, witness: URL, outFile: URL
    }

    static let d1 = Data("样本,值\nA,12\n".utf8)      // 写前原件
    static let d2 = Data("样本,值\nB,95\n".utf8)      // 合法回写内容
    static let dExt = Data("样本,值\n外部改动,7\n".utf8) // 外部并发改动
    static let dTwin = Data("样本,值\n乙,33\n".utf8)   // 同名异路径文件
    static let dWitness = Data("旁证,不变\n1,1\n".utf8)
    static let dOut = Data("样本,值\n外部,99\n".utf8)

    static func makeFixtures(_ base: URL, _ tag: String) throws -> Fixtures {
        let fm = FileManager.default
        let dir = base.appendingPathComponent(tag, isDirectory: true)
        if fm.fileExists(atPath: dir.path), !listing(dir).isEmpty {
            throw ReadIssue("用例目录非空，拒绝复用：\(tag)")
        }
        let root = dir.appendingPathComponent("档案", isDirectory: true)
        let jia = root.appendingPathComponent("实验甲", isDirectory: true)
        let yi = root.appendingPathComponent("实验乙", isDirectory: true)
        let outside = dir.appendingPathComponent("外部", isDirectory: true)
        for p in [jia, yi, outside] { try fm.createDirectory(at: p, withIntermediateDirectories: true) }
        let target = jia.appendingPathComponent("结果.csv")
        let twin = yi.appendingPathComponent("结果.csv")
        let witness = jia.appendingPathComponent("旁证.csv")
        let outFile = outside.appendingPathComponent("结果.csv")
        try d1.write(to: target); try dTwin.write(to: twin)
        try dWitness.write(to: witness); try dOut.write(to: outFile)
        for p in [target, twin, witness, outFile] {
            try fm.setAttributes([.posixPermissions: 0o640], ofItemAtPath: p.path)
        }
        return Fixtures(root: root, jia: jia, yi: yi, outside: outside,
                        target: target, twin: twin, witness: witness, outFile: outFile)
    }

    // MARK: C1 默认不写
    static func c1(_ base: URL) throws {
        let f = try makeFixtures(base, "C1")
        let h = [sha(f.target), sha(f.twin), sha(f.witness), sha(f.outFile)]
        begin("C1", policy: "默认不写",
              input: "合成 CSV；同名异路径文件 档案/实验甲/结果.csv 与 档案/实验乙/结果.csv；外部目录另有一份同名文件",
              call: "FolderArchive.index(root) + ArchiveOriginalSave.openSnapshot(source) + ArchiveOriginalSave.availableBackupDirectory(experiment:root:)",
              expect: "只读打开不改动任何字节、不创建备份目录、无暂存残留、备份目录发现为空")
        let snapshot = try FolderArchive.index(f.root)
        let opened = try ArchiveOriginalSave.openSnapshot(f.target)
        check(snapshot.sections[FolderArchive.canonical(f.jia)]?.count == 2, "索引读到实验甲两个文件")
        check(sha(f.target) == h[0], "目标字节不变", "sha256=\(h[0].prefix(16))")
        check(sha(f.twin) == h[1], "同名异路径文件不变", "sha256=\(h[1].prefix(16))")
        check(sha(f.witness) == h[2], "同目录旁证文件不变")
        check(sha(f.outFile) == h[3], "根目录外同名文件不变")
        check(opened.0.permissions & 0o777 == 0o640, "快照戳记录权限 0640", "got=\(String(format: "%04o", opened.0.permissions & 0o777))")
        check(!FileManager.default.fileExists(atPath: f.jia.appendingPathComponent(ArchiveOriginalSave.backupFolder).path),
              "未创建备份目录")
        check(ArchiveOriginalSave.availableBackupDirectory(experiment: f.jia, root: f.root) == nil,
              "备份目录发现返回空")
        check(listing(f.jia) == ["旁证.csv", "结果.csv"], "实验甲无新增条目", listing(f.jia).joined(separator: ","))
        check(noStage(f.jia) && noNewWorkDirs(), "无暂存残留与新增私有工作目录", newWorkDirs().joined(separator: ","))
        end("C1")
    }

    // MARK: C2 明确允许才写
    static func c2(_ base: URL) throws {
        let f = try makeFixtures(base, "C2")
        let h = [sha(f.twin), sha(f.witness), sha(f.outFile)]
        begin("C2", policy: "明确允许才写",
              input: "目标 档案/实验甲/结果.csv（0640，sha256=\(sha(d1).prefix(16))），期望戳=当前；回写内容 sha256=\(sha(d2).prefix(16))",
              call: "ArchiveOriginalSave.run(source:root:expected:write:)",
              expect: "目标变为新内容；写前备份逐字节等于旧内容；同名异路径、旁证、根外文件哈希不变；权限保留；无暂存残留")
        let stamp = try EditAuxSourceStamp(f.target)
        let originalMode = mode(f.target)
        var saved: ArchiveOriginalSave.Saved?
        var failure = ""
        do {
            saved = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: stamp) {
                try d2.write(to: $0, options: .withoutOverwriting)
            }
        } catch { failure = error.localizedDescription }
        guard let saved else {
            check(false, "保存调用成功", failure)
            end("C2"); return
        }
        check(failure.isEmpty, "保存调用成功")
        check(try Data(contentsOf: f.target) == d2, "目标写回新内容", "sha256=\(sha(f.target).prefix(16))")
        check(try Data(contentsOf: saved.backup) == d1, "写前备份逐字节等于旧内容", "sha256=\(sha(saved.backup).prefix(16))")
        check(saved.backup.deletingLastPathComponent() == f.jia.appendingPathComponent(ArchiveOriginalSave.backupFolder),
              "备份位于同实验目录的私有备份夹", saved.backup.lastPathComponent)
        check(mode(saved.backup.deletingLastPathComponent()) == "0700", "备份夹权限 0700", mode(saved.backup.deletingLastPathComponent()))
        check(mode(saved.backup) == originalMode, "备份文件权限与写前原件一致（fcopyfile 复制元数据）",
              "backup=\(mode(saved.backup)) original=\(originalMode)")
        check((saved.stamp?.permissions ?? 0) & 0o777 == 0o640, "目标权限保留 0640",
              String(format: "%04o", (saved.stamp?.permissions ?? 0) & 0o777))
        check(sha(f.twin) == h[0], "同名异路径文件哈希不变", "sha256=\(h[0].prefix(16))")
        check(sha(f.witness) == h[1], "旁证文件哈希不变")
        check(sha(f.outFile) == h[2], "根目录外文件哈希不变")
        check(ArchiveOriginalSave.availableBackupDirectory(experiment: f.jia, root: f.root) != nil, "备份目录可被发现")
        check(ArchiveOriginalSave.availableBackupDirectory(experiment: f.yi, root: f.root) == nil, "未保存的实验不产生备份目录")
        check(noStage(f.jia) && noNewWorkDirs(), "无暂存残留与新增私有工作目录", newWorkDirs().joined(separator: ","))
        end("C2")
    }

    // MARK: C3 冲突不覆盖
    static func c3(_ base: URL) throws {
        let f = try makeFixtures(base, "C3")
        begin("C3", policy: "冲突不覆盖",
              input: "先成功保存一次生成备份；再由外部改写目标；随后用过期戳与暂存期外部写入各尝试一次",
              call: "ArchiveOriginalSave.run(source:root:expected:write:)（过期戳 / 暂存期外部写入）",
              expect: "两次都被拒绝且提示未覆盖；目标保留外部写入字节；不新增备份；无暂存残留；同名异路径与根外文件不变")
        let first = try EditAuxSourceStamp(f.target)
        _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: first) {
            try d2.write(to: $0, options: .withoutOverwriting)
        }
        let backupsBefore = listing(f.jia.appendingPathComponent(ArchiveOriginalSave.backupFolder))
        let stale = try EditAuxSourceStamp(f.target)
        try dExt.write(to: f.target)                                  // 外部改写，使 stale 过期
        let twinHash = sha(f.twin), outHash = sha(f.outFile)
        var rejected = false, message = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: stale) {
                try d1.write(to: $0, options: .withoutOverwriting)
            }
        } catch { rejected = true; message = error.localizedDescription }
        check(rejected, "过期版本被拒绝", message)
        check(message.contains("未覆盖"), "错误提示声明未覆盖", message)
        check(try Data(contentsOf: f.target) == dExt, "目标保留外部写入字节", "sha256=\(sha(f.target).prefix(16))")
        check(listing(f.jia.appendingPathComponent(ArchiveOriginalSave.backupFolder)) == backupsBefore,
              "冲突后不新增备份", listing(f.jia.appendingPathComponent(ArchiveOriginalSave.backupFolder)).joined(separator: ","))

        // 暂存期间外部写入
        let fresh = try EditAuxSourceStamp(f.target)
        var raceRejected = false, raceMessage = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: fresh) { candidate in
                try d2.write(to: candidate, options: .withoutOverwriting)
                try d1.write(to: f.target)                            // 外部在暂存期间写入
            }
        } catch { raceRejected = true; raceMessage = error.localizedDescription }
        check(raceRejected, "暂存期外部写入被拒绝", raceMessage)
        check(raceMessage.contains("未覆盖"), "错误提示声明未覆盖", raceMessage)
        check(try Data(contentsOf: f.target) == d1, "目标保留暂存期外部字节", "sha256=\(sha(f.target).prefix(16))")
        check(listing(f.jia.appendingPathComponent(ArchiveOriginalSave.backupFolder)) == backupsBefore, "暂存冲突后不新增备份")
        check(noStage(f.jia) && noNewWorkDirs(), "无暂存残留与新增私有工作目录", newWorkDirs().joined(separator: ","))
        check(sha(f.twin) == twinHash && sha(f.outFile) == outHash, "同名异路径与根外文件不变")
        end("C3")
    }

    // MARK: C4 备份可恢复
    static func c4(_ base: URL) throws {
        let f = try makeFixtures(base, "C4")
        begin("C4", policy: "备份可恢复",
              input: "成功保存一次后取出备份文件；按用户方式把备份内容拷回原路径（应用本身只提供在访达打开备份夹），再用应用读取路径重开",
              call: "ArchiveOriginalSave.run(...) → 备份字节核对 → 文件级恢复 → ArchiveEditable.load(target) 重开",
              expect: "备份逐字节等于写前原件；恢复后目标哈希等于写前原件；重开读到写前内容；备份文件本身不被恢复动作改动；随后可继续保存并生成独立新备份")
        let stamp = try EditAuxSourceStamp(f.target)
        let saved = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: stamp) {
            try d2.write(to: $0, options: .withoutOverwriting)
        }
        let backupHash = sha(saved.backup)
        check(try Data(contentsOf: saved.backup) == d1, "备份逐字节等于写前原件", "sha256=\(backupHash.prefix(16))")
        // 重开确认当前是写后内容
        if case .delimited(let after) = try ArchiveEditable.load(f.target) {
            check(after.rows.first == ["样本", "值"] && after.rows.last == ["B", "95"], "写后重开读到新内容")
        } else { check(false, "写后重开为 CSV") }
        // 用户方式恢复：把备份字节写回原路径
        try Data(contentsOf: saved.backup).write(to: f.target)
        check(sha(f.target) == sha(d1), "恢复后目标哈希等于写前原件", "sha256=\(sha(f.target).prefix(16))")
        if case .delimited(let reopened) = try ArchiveEditable.load(f.target) {
            check(reopened.rows.last == ["A", "12"], "恢复后重开读到写前内容", reopened.rows.last?.joined(separator: "|") ?? "nil")
        } else { check(false, "恢复后重开为 CSV") }
        check(sha(saved.backup) == backupHash, "备份文件未被恢复动作改动")
        check(ArchiveOriginalSave.availableBackupDirectory(experiment: f.jia, root: f.root) == saved.backup.deletingLastPathComponent(),
              "备份夹仍可被发现")
        // 恢复后继续保存，生成独立新备份
        let stamp2 = try EditAuxSourceStamp(f.target)
        let second = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: stamp2) {
            try d2.write(to: $0, options: .withoutOverwriting)
        }
        check(try Data(contentsOf: second.backup) == d1, "恢复后再保存的备份等于写前原件")
        check(second.backup != saved.backup, "两次备份互不覆盖", second.backup.lastPathComponent)
        check(noStage(f.jia) && noNewWorkDirs(), "无暂存残留与新增私有工作目录", newWorkDirs().joined(separator: ","))
        end("C4")
    }

    // MARK: C5 取消
    static func c5(_ base: URL) throws {
        let f = try makeFixtures(base, "C5")
        begin("C5", policy: "取消（写入方中止）",
              input: "期望戳=当前；写入闭包先写出候选再抛出「用户取消保存」",
              call: "ArchiveOriginalSave.run(source:root:expected:write:)",
              expect: "整体失败并声明未覆盖；目标字节不变；不产生备份；无暂存文件与私有工作目录残留")
        let before = sha(f.target)
        let stamp = try EditAuxSourceStamp(f.target)
        var cancelled = false, message = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: stamp) { candidate in
                try d2.write(to: candidate, options: .withoutOverwriting)
                throw ReadIssue("用户取消保存")
            }
        } catch { cancelled = true; message = error.localizedDescription }
        check(cancelled, "取消后保存失败", message)
        check(message.contains("未覆盖") || message.contains("用户取消保存"),
              "错误信息如实报告取消原因，未伪装成功", message)
        check(sha(f.target) == before, "目标字节不变", "sha256=\(before.prefix(16))")
        check(listing(f.jia) == ["旁证.csv", "结果.csv"], "实验甲无新增条目", listing(f.jia).joined(separator: ","))
        check(!FileManager.default.fileExists(atPath: f.jia.appendingPathComponent(ArchiveOriginalSave.backupFolder).path),
              "取消后不留下备份目录")
        check(noStage(f.jia) && noNewWorkDirs(), "无暂存与新增私有工作目录残留", newWorkDirs().joined(separator: ","))
        end("C5")
    }

    // MARK: C6 越界链接拒绝
    static func c6(_ base: URL) throws {
        let f = try makeFixtures(base, "C6")
        let fm = FileManager.default
        begin("C6", policy: "越界链接拒绝",
              input: "a) 目标是符号链接指向根外同名文件；b) 备份夹是符号链接指向根外目录；c) 目标本身位于档案根之外",
              call: "ArchiveOriginalSave.run(source:root:expected:write:)",
              expect: "三种情形全部拒绝且不写任何字节；根外目录无新增文件；实验目录无暂存与备份残留")
        let outBefore = listing(f.outside), outHash = sha(f.outFile), targetHash = sha(f.target)
        // a) 源是符号链接
        let link = f.jia.appendingPathComponent("链接.csv")
        try fm.createSymbolicLink(at: link, withDestinationURL: f.outFile)
        var aRejected = false, aMessage = ""
        do {
            let s = try EditAuxSourceStamp(link)
            _ = try ArchiveOriginalSave.run(source: link, root: f.root, expected: s) {
                try d2.write(to: $0, options: .withoutOverwriting)
            }
        } catch { aRejected = true; aMessage = error.localizedDescription }
        check(aRejected, "符号链接目标被拒绝", aMessage)
        check(sha(f.outFile) == outHash, "链接指向的根外文件不变")
        // b) 备份夹是链接
        let badBackup = f.jia.appendingPathComponent(ArchiveOriginalSave.backupFolder)
        try fm.createSymbolicLink(at: badBackup, withDestinationURL: f.outside)
        let stamp = try EditAuxSourceStamp(f.target)
        var bRejected = false, bMessage = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: stamp) {
                try d2.write(to: $0, options: .withoutOverwriting)
            }
        } catch { bRejected = true; bMessage = error.localizedDescription }
        check(bRejected, "备份夹为链接时被拒绝", bMessage)
        check(bMessage.contains("未覆盖"), "错误提示声明未覆盖", bMessage)
        check(sha(f.target) == targetHash, "目标字节不变")
        check(listing(f.outside) == outBefore, "根外目录无新增文件", listing(f.outside).joined(separator: ","))
        // c) 目标在档案根之外
        let outStamp = try EditAuxSourceStamp(f.outFile)
        var cRejected = false, cMessage = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.outFile, root: f.root, expected: outStamp) {
                try d2.write(to: $0, options: .withoutOverwriting)
            }
        } catch { cRejected = true; cMessage = error.localizedDescription }
        check(cRejected, "档案根之外的目标被拒绝", cMessage)
        check(sha(f.outFile) == outHash, "根外文件不变")
        check(listing(f.outside) == outBefore, "根外目录仍无新增文件", listing(f.outside).joined(separator: ","))
        check(noStage(f.jia) && noNewWorkDirs(), "无暂存残留与新增私有工作目录", newWorkDirs().joined(separator: ","))
        end("C6")
    }

    // MARK: C7 无权写入拒绝
    static func c7(_ base: URL) throws {
        let f = try makeFixtures(base, "C7")
        let fm = FileManager.default
        begin("C7", policy: "无权写入拒绝",
              input: "a) 目标权限 0444；b) 所在目录权限 0500（只读）；c) 目标存在第二个硬链接",
              call: "ArchiveOriginalSave.run(source:root:expected:write:)",
              expect: "三种情形全部拒绝且声明未覆盖；目标与链接对端字节不变；不产生备份与暂存残留")
        // a) 只读文件
        try fm.setAttributes([.posixPermissions: 0o444], ofItemAtPath: f.target.path)
        let aHash = sha(f.target)
        let aStamp = try EditAuxSourceStamp(f.target)
        var aRejected = false, aMessage = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: aStamp) {
                try d2.write(to: $0, options: .withoutOverwriting)
            }
        } catch { aRejected = true; aMessage = error.localizedDescription }
        check(aRejected, "0444 只读文件被拒绝", aMessage)
        check(aMessage.contains("未覆盖") || aMessage.contains("另存副本"), "错误提示声明未写入/另存", aMessage)
        check(sha(f.target) == aHash, "目标字节不变")
        try fm.setAttributes([.posixPermissions: 0o640], ofItemAtPath: f.target.path)

        // b) 只读目录
        try fm.setAttributes([.posixPermissions: 0o500], ofItemAtPath: f.jia.path)
        let bHash = sha(f.target)
        let bStamp = try EditAuxSourceStamp(f.target)
        var bRejected = false, bMessage = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: bStamp) {
                try d2.write(to: $0, options: .withoutOverwriting)
            }
        } catch { bRejected = true; bMessage = error.localizedDescription }
        check(bRejected, "只读目录内保存被拒绝", bMessage)
        check(bMessage.contains("未覆盖"), "错误提示声明未覆盖", bMessage)
        check(sha(f.target) == bHash, "目标字节不变")
        try fm.setAttributes([.posixPermissions: 0o700], ofItemAtPath: f.jia.path)

        // c) 硬链接
        let hard = f.jia.appendingPathComponent("硬链接.csv")
        try fm.linkItem(at: f.target, to: hard)
        let cHash = sha(f.target)
        let cStamp = try EditAuxSourceStamp(f.target)
        var cRejected = false, cMessage = ""
        do {
            _ = try ArchiveOriginalSave.run(source: f.target, root: f.root, expected: cStamp) {
                try d2.write(to: $0, options: .withoutOverwriting)
            }
        } catch { cRejected = true; cMessage = error.localizedDescription }
        check(cRejected, "多硬链接目标被拒绝", cMessage)
        check(cMessage.contains("未覆盖") || cMessage.contains("另存副本"), "错误提示声明未写入/另存", cMessage)
        check(sha(f.target) == cHash && sha(hard) == cHash, "目标与链接对端字节不变")
        check(Set(listing(f.jia)) == ["硬链接.csv", "旁证.csv", "结果.csv"], "实验甲无备份与暂存残留",
              listing(f.jia).joined(separator: ","))
        check(!fm.fileExists(atPath: f.jia.appendingPathComponent(ArchiveOriginalSave.backupFolder).path), "未创建备份目录")
        check(noNewWorkDirs(), "无新增私有工作目录残留", newWorkDirs().joined(separator: ","))
        end("C7")
    }

    static func main() {
        let args = CommandLine.arguments
        guard args.count >= 2 else {
            fputs("usage: mac01-save-harness <base-dir> [C1..C7|all]\n", stderr); exit(2)
        }
        let base = URL(fileURLWithPath: args[1], isDirectory: true)
        let which = args.count >= 3 ? args[2] : "all"
        let all = ["C1", "C2", "C3", "C4", "C5", "C6", "C7"]
        let selected = which == "all" ? all : all.filter { $0 == which }
        guard !selected.isEmpty else {
            fputs("unknown case: \(which)\n", stderr); exit(2)
        }
        baselineWorkDirs = Set(workDirs())
        let tmpdirEnv = ProcessInfo.processInfo.environment["TMPDIR"] ?? ""
        let appTemp = FileManager.default.temporaryDirectory.standardizedFileURL.path
        let envTemp = tmpdirEnv.isEmpty ? "" : URL(fileURLWithPath: tmpdirEnv).standardizedFileURL.path
        print("harness-cases:", selected.joined(separator: ","))
        print("app-temporary-directory-equals-TMPDIR:", appTemp == envTemp)
        print("pre-existing-private-work-dirs:", baselineWorkDirs.count)
        do {
            try FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
            for id in selected {
                switch id {
                case "C1": try c1(base)
                case "C2": try c2(base)
                case "C3": try c3(base)
                case "C4": try c4(base)
                case "C5": try c5(base)
                case "C6": try c6(base)
                default: try c7(base)
                }
            }
            print("SUMMARY cases=\(selected.count) asserts=\(totalAsserts) failed=\(totalFailed)")
            exit(totalFailed == 0 ? 0 : 2)
        } catch {
            fputs("HARNESS ERROR: \(error.localizedDescription)\n", stderr)
            print("SUMMARY cases=\(selected.count) asserts=\(totalAsserts) failed=\(totalFailed) aborted=true")
            exit(2)
        }
    }
}
