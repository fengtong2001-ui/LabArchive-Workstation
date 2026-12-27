import AppKit
import WebKit
import Foundation
import CryptoKit
import UniformTypeIdentifiers

private func jsonData(_ value: Any) -> Data? {
    try? JSONSerialization.data(withJSONObject: value, options: [.fragmentsAllowed, .sortedKeys])
}

private let supportedImageExts: Set<String> = ["png", "tif", "tiff", "jpg", "jpeg"]
private let supportedDataExts: Set<String> = ["xlsx", "xlsm", "csv", "tsv", "txt"]
private let recentProjectsKey = "labarchive.recentProjects"

private func findPythonExecutable() -> URL? {
    let candidates = ["/usr/bin/python3", "/opt/homebrew/bin/python3", "/usr/local/bin/python3"]
    return candidates.first { FileManager.default.isExecutableFile(atPath: $0) }.map { URL(fileURLWithPath: $0) }
}

final class WorkstationWebView: WKWebView {
    var onFilesDropped: (([String]) -> Void)?
    var onDataFilesDropped: (([String]) -> Void)?
    var onProjectFolderDropped: ((String) -> Void)?

    override init(frame: CGRect, configuration: WKWebViewConfiguration) {
        super.init(frame: frame, configuration: configuration)
        registerForDraggedTypes([.fileURL])
    }

    required init?(coder: NSCoder) {
        super.init(coder: coder)
        registerForDraggedTypes([.fileURL])
    }

    private func extractDroppedDirectory(from info: NSDraggingInfo) -> String? {
        guard let urls = info.draggingPasteboard.readObjects(
            forClasses: [NSURL.self],
            options: [.urlReadingFileURLsOnly: true]
        ) as? [URL], urls.count == 1, let url = urls.first, url.isFileURL else { return nil }
        guard url.pathExtension.lowercased() != "app" else { return nil }
        var isDirectory: ObjCBool = false
        guard FileManager.default.fileExists(atPath: url.path, isDirectory: &isDirectory),
              isDirectory.boolValue else { return nil }
        return url.path
    }

    private func extractImagePaths(from info: NSDraggingInfo) -> [String] {
        guard let urls = info.draggingPasteboard.readObjects(
            forClasses: [NSURL.self],
            options: [.urlReadingFileURLsOnly: true]
        ) as? [URL] else { return [] }
        return urls.compactMap { url in
            guard url.isFileURL else { return nil }
            let ext = url.pathExtension.lowercased()
            guard supportedImageExts.contains(ext) else { return nil }
            var isDir: ObjCBool = false
            guard FileManager.default.fileExists(atPath: url.path, isDirectory: &isDir), !isDir.boolValue else {
                return nil
            }
            return url.path
        }
    }

    private func extractDataFilePaths(from info: NSDraggingInfo) -> [String] {
        guard let urls = info.draggingPasteboard.readObjects(
            forClasses: [NSURL.self],
            options: [.urlReadingFileURLsOnly: true]
        ) as? [URL] else { return [] }
        return urls.compactMap { url in
            guard url.isFileURL else { return nil }
            let ext = url.pathExtension.lowercased()
            guard supportedDataExts.contains(ext) else { return nil }
            var isDir: ObjCBool = false
            guard FileManager.default.fileExists(atPath: url.path, isDirectory: &isDir), !isDir.boolValue else {
                return nil
            }
            return url.path
        }
    }

    override func draggingEntered(_ sender: NSDraggingInfo) -> NSDragOperation {
        (extractDroppedDirectory(from: sender) != nil
            || !extractImagePaths(from: sender).isEmpty
            || !extractDataFilePaths(from: sender).isEmpty) ? .copy : []
    }

    override func draggingUpdated(_ sender: NSDraggingInfo) -> NSDragOperation {
        (extractDroppedDirectory(from: sender) != nil
            || !extractImagePaths(from: sender).isEmpty
            || !extractDataFilePaths(from: sender).isEmpty) ? .copy : []
    }

    override func performDragOperation(_ sender: NSDraggingInfo) -> Bool {
        if let dirPath = extractDroppedDirectory(from: sender) {
            onProjectFolderDropped?(dirPath)
            return true
        }
        let dataPaths = extractDataFilePaths(from: sender)
        if !dataPaths.isEmpty {
            onDataFilesDropped?(dataPaths)
            return true
        }
        let paths = extractImagePaths(from: sender)
        guard !paths.isEmpty else { return false }
        onFilesDropped?(paths)
        return true
    }
}

private final class RequestTimeoutState: @unchecked Sendable {
    var timedOut = false
}

final class PythonBridge {
    private static let stderrRotateMaxBytes: UInt64 = 2 * 1024 * 1024
    private let resources: URL
    private let queue = DispatchQueue(label: "org.labarchive.mac.python-rpc")
    private let ioQueue = DispatchQueue(label: "org.labarchive.mac.python-rpc-io")
    private let stateLock = NSLock()
    private var process: Process?
    private var input: Pipe?
    private var output: Pipe?
    private var stderrHandle: FileHandle?
    private var lineReader: JSONLineReader?
    private var launched = false
    private var stopped = false
    private var sequence = 0
    var onUnexpectedExit: (() -> Void)?

    init(resources: URL) throws {
        self.resources = resources
        try startProcessLocked()
    }

    static func rotateStderrLogIfNeeded(at logURL: URL, maxBytes: UInt64 = stderrRotateMaxBytes) {
        let fm = FileManager.default
        guard fm.fileExists(atPath: logURL.path),
              let attrs = try? fm.attributesOfItem(atPath: logURL.path),
              let size = (attrs[.size] as? NSNumber)?.uint64Value,
              size > maxBytes else { return }
        let oldURL = URL(fileURLWithPath: logURL.path + ".old")
        if fm.fileExists(atPath: oldURL.path) {
            try? fm.removeItem(at: oldURL)
        }
        try? fm.moveItem(at: logURL, to: oldURL)
    }

    private func startProcessLocked() throws {
        guard let pythonURL = findPythonExecutable() else {
            throw NSError(domain: "LabArchiveHost", code: 10,
                          userInfo: [NSLocalizedDescriptionKey: "未在本机找到可用的 python3，请先确认系统 Python 环境可用"])
        }
        let runtimeRoot = resources.appendingPathComponent("AppRuntime", isDirectory: true)
        let bridge = runtimeRoot.appendingPathComponent("runtime/mac_bridge.py")
        guard FileManager.default.fileExists(atPath: bridge.path) else {
            throw NSError(domain: "LabArchiveHost", code: 1,
                          userInfo: [NSLocalizedDescriptionKey: "应用包内缺少 Python 桥接资源"])
        }
        let appSupport = try FileManager.default.url(for: .applicationSupportDirectory,
                                                      in: .userDomainMask, appropriateFor: nil,
                                                      create: true)
            .appendingPathComponent("LabArchiveWorkstation", isDirectory: true)
        try FileManager.default.createDirectory(at: appSupport, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        let logURL = appSupport.appendingPathComponent("runtime-stderr.log")
        Self.rotateStderrLogIfNeeded(at: logURL)
        if !FileManager.default.fileExists(atPath: logURL.path) {
            FileManager.default.createFile(atPath: logURL.path, contents: nil,
                                           attributes: [.posixPermissions: 0o600])
        }
        let errHandle = try FileHandle(forWritingTo: logURL)
        _ = try? errHandle.seekToEnd()

        let inPipe = Pipe()
        let outPipe = Pipe()
        let proc = Process()
        let reader = JSONLineReader(handle: outPipe.fileHandleForReading)
        reader.reset()

        proc.executableURL = pythonURL
        proc.arguments = [bridge.path]
        proc.currentDirectoryURL = resources
        proc.environment = [
            "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "LANG": ProcessInfo.processInfo.environment["LANG"] ?? "en_US.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1", "LABARCHIVE_SESSION_REQUIRED": "1"
        ]
        for key in ["LABARCHIVE_UPDATER_TEST_BASE_URL", "LABARCHIVE_UPDATER_PREFS_PATH"] {
            proc.environment?[key] = ProcessInfo.processInfo.environment[key]
        }
        if let customPresets = ProcessInfo.processInfo.environment["LABARCHIVE_USER_PRESETS_PATH"] {
            proc.environment?["LABARCHIVE_USER_PRESETS_PATH"] = customPresets
        }
        let imageJ = resources.appendingPathComponent("ImageJ", isDirectory: true)
        proc.environment?["LABARCHIVE_IMAGEJ_JAVA"] = imageJ
            .appendingPathComponent("jre-21/Contents/Home/bin/java").path
        proc.environment?["LABARCHIVE_IMAGEJ_JAR"] = imageJ.appendingPathComponent("ij-1.54p.jar").path
        proc.environment?["LABARCHIVE_IMAGEJ_HELPER_CLASSES"] = imageJ
            .appendingPathComponent("helper/ImageJHelper.class").path
        proc.standardInput = inPipe
        proc.standardOutput = outPipe
        proc.standardError = errHandle
        proc.terminationHandler = { [weak self, weak proc] _ in
            guard let self = self else { return }
            self.stateLock.lock()
            let shouldNotify = !self.stopped && self.process === proc
            if shouldNotify {
                self.launched = false
            }
            self.stateLock.unlock()
            if shouldNotify {
                self.onUnexpectedExit?()
            }
        }
        try proc.run()

        self.process = proc
        self.input = inPipe
        self.output = outPipe
        self.stderrHandle = errHandle
        self.lineReader = reader
        self.launched = true
    }

    func restartIfNeeded() -> Bool {
        ioQueue.sync {
            stateLock.lock()
            defer { stateLock.unlock() }
            guard !stopped else { return false }
            if let proc = process, proc.isRunning { return true }
            cleanupPipesLocked()
            do {
                try startProcessLocked()
                return true
            } catch {
                launched = false
                return false
            }
        }
    }

    private func cleanupPipesLocked() {
        try? input?.fileHandleForWriting.close()
        try? output?.fileHandleForReading.close()
        try? stderrHandle?.close()
        input = nil
        output = nil
        stderrHandle = nil
        lineReader = nil
    }

    func request(id: Any, method: String, params: [String: Any], timeoutSeconds: TimeInterval = 45,
                 completion: @escaping ([String: Any]) -> Void) {
        ioQueue.async { [weak self] in
            guard let self = self else { return }
            self.stateLock.lock()
            let isStopped = self.stopped
            let isLaunched = self.launched
            let activeProc = self.process
            let inHandle = self.input?.fileHandleForWriting
            let reader = self.lineReader
            self.stateLock.unlock()

            guard !isStopped, isLaunched, let proc = activeProc, let handle = inHandle, let reader = reader else {
                completion(["id": id, "ok": false, "result": NSNull(),
                            "error": ["code": "internal_error", "message": "本地分析服务暂时不可用，请重试或重新打开项目",
                                      "reason": "runtime_unavailable", "recoverable": true,
                                      "actions": ["retry"]]])
                return
            }
            let requestPayload: [String: Any] = ["id": id, "method": method, "params": params]
            guard var data = jsonData(requestPayload) else {
                completion(["id": id, "ok": false, "result": NSNull(),
                            "error": ["code": "invalid_request", "message": "请求无法编码为 JSON",
                                      "reason": "json_encode_error", "recoverable": true,
                                      "actions": ["retry"]]])
                return
            }
            data.append(0x0A)
            // All reads and writes to timeoutState.timedOut are strictly serialized on self.queue.
            let timeoutState = RequestTimeoutState()
            let timer = DispatchWorkItem { [weak proc] in
                timeoutState.timedOut = true
                if let p = proc, p.isRunning { p.terminate() }
            }
            self.queue.asyncAfter(deadline: .now() + timeoutSeconds, execute: timer)
            let finishAndCheckTimeout: () -> Bool = { [weak self] in
                guard let self = self else {
                    timer.cancel()
                    return false
                }
                return self.queue.sync {
                    timer.cancel()
                    return timeoutState.timedOut
                }
            }
            do {
                try handle.write(contentsOf: data)
                let responseData = try reader.readLine()
                _ = finishAndCheckTimeout()
                guard let object = try JSONSerialization.jsonObject(with: responseData) as? [String: Any] else {
                    throw NSError(domain: "LabArchiveHost", code: 2,
                                  userInfo: [NSLocalizedDescriptionKey: "本地分析服务返回了无效响应"])
                }
                completion(object)
            } catch {
                let didTimeOut = finishAndCheckTimeout()
                let msg = didTimeOut ? "本地分析服务响应超时，正在自动恢复…" : "本地分析服务连接中断，正在自动恢复…"
                completion(["id": id, "ok": false, "result": NSNull(),
                            "error": ["code": "internal_error", "message": msg,
                                      "reason": didTimeOut ? "rpc_timeout" : "rpc_io_error",
                                      "recoverable": true, "actions": ["retry"]]])
            }
        }
    }

    func shutdown() {
        stateLock.lock()
        guard !stopped else { stateLock.unlock(); return }
        stopped = true
        let child = process
        stateLock.unlock()
        // A pending RPC may itself be blocked on the serial I/O queue.
        let finished = DispatchSemaphore(value: 0)
        ioQueue.async { [weak self] in
            guard let self = self else { return }
            defer { finished.signal() }
            if let proc = child, proc.isRunning, let handle = self.input?.fileHandleForWriting {
                if var data = jsonData(["id": "shutdown", "method": "runtime.close", "params": [:]]) {
                    data.append(0x0A)
                    try? handle.write(contentsOf: data)
                }
                try? handle.close()
                while proc.isRunning { Thread.sleep(forTimeInterval: 0.02) }
            }
            self.stateLock.lock()
            self.cleanupPipesLocked()
            self.process = nil
            self.launched = false
            self.stateLock.unlock()
        }
        if finished.wait(timeout: .now() + 1.5) == .timedOut, let proc = child, proc.isRunning {
            proc.terminate()
            if finished.wait(timeout: .now() + 0.4) == .timedOut, proc.isRunning {
                _ = Darwin.kill(proc.processIdentifier, SIGKILL)
                _ = finished.wait(timeout: .now() + 0.3)
            }
        }
    }
}

private final class UpdateTransfer: NSObject, URLSessionDownloadDelegate, @unchecked Sendable {
    static let repo = "fengtong2001-ui/LabArchive-Workstation"
    let base = ProcessInfo.processInfo.environment["LABARCHIVE_UPDATER_TEST_BASE_URL"] ?? ""
    private var session: URLSession?
    private var queue: [(URL, URL?)] = []
    private var result: [String: Any] = [:]
    var completion: (([String: Any]) -> Void)?
    var progress: (([String: Any]) -> Void)?
    var busy: Bool { session != nil }

    private func allowed(_ url: URL) -> Bool {
        guard url.user == nil, url.password == nil, let host = url.host else { return false }
        if !base.isEmpty {
            guard let root = URL(string: base) else { return false }
            return url.scheme == "http" && root.scheme == "http" && host == root.host &&
                ["127.0.0.1", "localhost"].contains(host) && url.port == root.port
        }
        return url.scheme == "https" && url.port == nil &&
            ["api.github.com", "github.com", "objects.githubusercontent.com",
             "release-assets.githubusercontent.com"].contains(host)
    }

    static func failure(_ message: String, _ code: String = "offline") -> [String: Any] {
        ["ok": false, "offline": code == "offline", "message": message,
         "error": ["code": code, "message": message, "recoverable": true] as [String: Any]]
    }

    func start(_ release: [String: Any]?, done: @escaping ([String: Any]) -> Void) {
        guard !busy else { done(Self.failure("正在检查或下载更新", "busy")); return }
        result = [:]
        if let release = release {
            guard release["updateAvailable"] as? Bool == true,
                  let tag = release["tag"] as? String, let name = release["zipName"] as? String,
                  tag.range(of: #"^v?[0-9]+\.[0-9]+(\.[0-9]+)?$"#, options: .regularExpression) != nil,
                  name.lowercased().hasSuffix(".zip"),
                  !name.contains("/"), !name.contains(":"),
                  let zip = URL(string: release["zipUrl"] as? String ?? ""), allowed(zip),
                  let sums = URL(string: release["checksumUrl"] as? String ?? ""), allowed(sums),
                  let cacheRoot = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first else {
                done(Self.failure("请先检查可用更新", "no_update")); return
            }
            var cache = cacheRoot.appendingPathComponent("LabArchiveWorkstation/Updates")
            if !base.isEmpty {
                guard let prefs = ProcessInfo.processInfo.environment["LABARCHIVE_UPDATER_PREFS_PATH"] else {
                    done(Self.failure("测试下载需要隔离目录", "unsafe_path")); return
                }
                let sandbox = URL(fileURLWithPath: prefs).deletingLastPathComponent()
                let path = sandbox.resolvingSymlinksInPath().path
                guard path.hasPrefix("/private/tmp/") || path.hasPrefix("/tmp/") else {
                    done(Self.failure("测试下载目录必须位于临时目录", "unsafe_path")); return
                }
                cache = sandbox.appendingPathComponent("Updates")
            }
            let folder = cache.appendingPathComponent(tag)
            do {
                try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true,
                                                         attributes: [.posixPermissions: 0o700])
                guard folder.resolvingSymlinksInPath().path == cache.resolvingSymlinksInPath()
                    .appendingPathComponent(tag).path else {
                    done(Self.failure("缓存路径不安全", "unsafe_path")); return
                }
            } catch { done(Self.failure("无法创建下载目录", "cache_error")); return }
            let archive = folder.appendingPathComponent(name)
            let checksum = folder.appendingPathComponent("SHA256SUMS.txt")
            queue = [(sums, checksum), (zip, archive)]
            result = ["zipPath": archive.path, "checksumPath": checksum.path]
        } else {
            let api = base.isEmpty ? "https://api.github.com" : base
            guard let url = URL(string: api + "/repos/" + Self.repo + "/releases/latest"), allowed(url)
            else { done(Self.failure("更新地址不在允许列表中", "url_denied")); return }
            queue = [(url, nil)]
        }
        completion = done
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 12
        config.timeoutIntervalForResource = release == nil ? 12 : 900
        config.httpShouldSetCookies = false
        session = URLSession(configuration: config, delegate: self, delegateQueue: .main)
        next()
    }

    private func next() {
        var request = URLRequest(url: queue[0].0, timeoutInterval: 12)
        let version = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0"
        request.setValue("LabArchive-Workstation/" + version, forHTTPHeaderField: "User-Agent")
        if queue[0].1 == nil { request.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept") }
        session?.downloadTask(with: request).resume()
    }

    private func finish(_ response: [String: Any]) {
        session?.invalidateAndCancel()
        session = nil
        let done = completion
        completion = nil
        done?(response)
    }

    func cancel() { finish(Self.failure("更新已取消", "cancelled")) }

    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(request.url.map(allowed) == true ? request : nil)
    }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didWriteData bytesWritten: Int64,
                    totalBytesWritten received: Int64, totalBytesExpectedToWrite total: Int64) {
        guard session === self.session else { return }
        let archive = queue[0].1?.pathExtension.lowercased() == "zip"
        if received > (archive ? 1073741824 : 4194304) {
            finish(Self.failure("更新数据过大", "oversize")); return
        }
        if archive {
            progress?(["phase": "downloading", "bytesReceived": received, "totalBytes": max(total, 0),
                       "percent": total > 0 ? min(100, Double(received) * 100 / Double(total)) : 0])
        }
    }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask,
                    didFinishDownloadingTo location: URL) {
        guard session === self.session else { return }
        guard (downloadTask.response as? HTTPURLResponse)?.statusCode == 200 else {
            finish(Self.failure("无法获取更新，请检查网络或稍后重试")); return
        }
        do {
            if let dest = queue[0].1 {
                let fm = FileManager.default
                if fm.fileExists(atPath: dest.path) {
                    guard try dest.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey]).isRegularFile == true
                    else { finish(Self.failure("缓存文件异常", "unsafe_path")); return }
                    try fm.removeItem(at: dest)
                }
                try fm.moveItem(at: location, to: dest)
            } else {
                result["release"] = try JSONSerialization.jsonObject(with: Data(contentsOf: location))
            }
            queue.removeFirst()
            if queue.isEmpty { finish(["ok": true, "result": result]) } else { next() }
        } catch { finish(Self.failure("无法读取更新信息或保存下载文件", "download_failed")) }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        if session === self.session && error != nil { finish(Self.failure("更新连接失败，请检查网络或稍后再试")) }
    }
}

final class WorkstationWindow: NSObject, NSWindowDelegate, WKNavigationDelegate,
                               WKUIDelegate, WKScriptMessageHandler {
    private let window: NSWindow
    private let webView: WorkstationWebView
    private let webRoot: URL
    private let bridge: PythonBridge
    private var disposed = false
    private let updates = UpdateTransfer()
    private var pendingDownload: UUID?
    private var transferState: String?
    private var relaunchDeadline = Date.distantPast
    private var recovering = false
    private var currentProjectPath: String?
    private var currentSaveStage: String = "clean"
    private var pendingWrites: Int = 0
    private var projectLease: [String: Any] = [:]
    private var switching = false
    private var closeReady = false
    private var pdfExporters: [UUID: OffscreenPdfExporter] = [:]

    private static let writeMethods: Set<String> = [
        "project.flush", "prism.graph.render", "grid.edit", "prism.table.create", "prism.table.import_image", "prism.table.paste",
        "prism.table.edit", "prism.table.exclude", "prism.table.structure",
        "prism.analysis.run", "prism.analysis.select_for_paper",
        "prism.graph.update_style", "prism.graph.export_svg", "prism.figure.create", "prism.figure.update", "prism.figure.export_svg",
        "wb_slot.sync_blot", "wb_slot.send_to_prism", "wb_notebook.save",
        "project.import_image_bytes",
        "data.import_files", "cck8.update", "cck8.send_to_prism", "table.import_spreadsheets",
        "image.measure", "image.measure_batch", "image.measure_batch_undo", "image.send_to_prism",
        "measurement.point", "measurement.delete",
        "document.create_blank", "project.import_docx", "document.insert_text",
        "document.insert_citation", "document.citation_style", "document.upgrade_frozen",
        "references.merge", "history.undo", "history.redo",
        "files.save_draft", "files.confirm", "files.commit", "files.save_as", "files.reload",
        "cloud.migrate", "cloud.webdav.configure", "cloud.webdav.sync",
        "export.save_asset"
    ]

    init(window: NSWindow, webView: WorkstationWebView, webRoot: URL, bridge: PythonBridge) {
        self.window = window
        self.webView = webView
        self.webRoot = webRoot
        self.bridge = bridge
        super.init()
        self.webView.onFilesDropped = { [weak self] paths in
            self?.handleDroppedImages(paths: paths)
        }
        self.webView.onDataFilesDropped = { [weak self] paths in
            self?.handleDroppedDataFiles(paths: paths)
        }
        self.webView.onProjectFolderDropped = { [weak self] folderPath in
            self?.handleDroppedProjectFolder(path: folderPath)
        }
        self.bridge.onUnexpectedExit = { [weak self] in
            self?.recoverBridgeAfterCrash()
        }
    }

    func userContentController(_ userContentController: WKUserContentController,
                               didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame,
              let object = message.body as? [String: Any],
              let method = object["method"] as? String else { return }
        let id = object["id"] ?? NSNull()
        let params = object["params"] as? [String: Any] ?? [:]
        if method == "host.updaterCheck" || method == "host.updaterDownload" {
            guard !updates.busy, pendingDownload == nil else {
                deliver(id: id, response: UpdateTransfer.failure("正在检查或下载更新", "busy")); return
            }
            transferState = method == "host.updaterCheck" ? "checking" : "downloading"
            let done: ([String: Any]) -> Void = { [weak self] reply in
                self?.transferState = nil
                self?.deliver(id: id, response: reply)
            }
            updates.progress = { [weak self] event in
                guard let data = jsonData(event), let json = String(data: data, encoding: .utf8) else { return }
                self?.webView.evaluateJavaScript("window.__labUpdaterProgress?.(\(json));", completionHandler: nil)
            }
            if method == "host.updaterCheck" {
                updates.start(nil, done: done)
            } else {
                let ticket = UUID()
                pendingDownload = ticket
                bridge.request(id: id, method: "updater.status", params: [:]) { [weak self] response in
                    DispatchQueue.main.async {
                        guard let self = self, !self.disposed else { return }
                        guard self.pendingDownload == ticket else {
                            self.deliver(id: id, response: UpdateTransfer.failure("更新已取消", "cancelled")); return
                        }
                        self.pendingDownload = nil
                        let status = response["result"] as? [String: Any]
                        self.updates.start(status?["lastCheck"] as? [String: Any] ?? [:], done: done)
                    }
                }
            }
            return
        }
        if method == "host.updaterCancel" {
            pendingDownload = nil
            transferState = nil
            updates.cancel()
            deliver(id: id, response: ["ok": true, "result": ["cancelled": true]])
            return
        }
        if method == "host.updaterRelaunchAfterStage" {
            guard Date() < relaunchDeadline else {
                deliver(id: id, response: UpdateTransfer.failure("尚未启动安装", "not_installing")); return
            }
            deliver(id: id, response: ["ok": true, "result": ["terminating": true]])
            NSApp.terminate(nil)
            return
        }
        if method == "host.openReleasePage" {
            let root = "https://github.com/" + UpdateTransfer.repo + "/releases"
            let raw = params["url"] as? String ?? root
            guard raw == root || raw == root + "/latest" ||
                    (raw.hasPrefix(root + "/tag/") && String(raw.dropFirst(root.count + 5))
                        .range(of: #"^v?[0-9]+\.[0-9]+(\.[0-9]+)?$"#, options: .regularExpression) != nil),
                  let url = URL(string: raw) else {
                deliver(id: id, response: UpdateTransfer.failure("发布页地址无效", "url_denied")); return
            }
            deliver(id: id, response: ["ok": true, "result": ["opened": NSWorkspace.shared.open(url)]])
            return
        }
        if method == "host.openProject" {
            chooseProjectFolder(id: id)
            return
        }
        if method == "host.newDemo" {
            chooseDemoParent(id: id)
            return
        }
        if method == "host.importImages" {
            chooseImagesForImport(id: id)
            return
        }
        if method == "host.importDataFiles" {
            chooseDataFilesForImport(id: id, params: params)
            return
        }
        if method == "host.pasteImage" {
            pasteImageFromClipboard(id: id)
            return
        }
        if method == "host.importDocx" {
            chooseDocxForImport(id: id)
            return
        }
        if method == "host.getRecentProjects" {
            deliver(id: id, response: ["id": id, "ok": true, "result": ["projects": validRecentProjects()], "error": NSNull()])
            return
        }
        if method == "host.openRecentProject" {
            guard let path = params["path"] as? String, !path.isEmpty else { return }
            openProject(path: path, id: id)
            return
        }
        if method == "host.copyToClipboard" {
            copyToClipboard(id: id, params: params)
            return
        }
        if method == "host.copyImageToClipboard" {
            copyImageToClipboard(id: id, params: params)
            return
        }
        if method == "host.exportPdfFromSvg" {
            exportPdfFromSvg(id: id, params: params)
            return
        }
        if method == "host.revealExport" {
            revealExport(id: id, params: params)
            return
        }
        let allowed: Set<String> = [
            "updater.status", "updater.prefs", "updater.check", "updater.verify_and_stage", "updater.apply",
            "cloud.detect", "cloud.status", "cloud.hydrate", "cloud.migrate", "cloud.webdav.test", "cloud.webdav.configure", "cloud.webdav.preview", "cloud.webdav.sync",
            "ping", "project.summary", "project.flush", "project.files", "project.reload_current", "project.import_image_bytes", "grid.open", "grid.view", "grid.edit",
            "prism.selection_stats",
            "wb.notebook.compute",
            "prism.workspace",
            "prism.table.create",
            "prism.table.import_image",
            "prism.table.paste",
            "prism.table.edit",
            "prism.table.exclude",
            "prism.table.structure",
            "prism.analysis.run",
            "prism.analysis.select_for_paper",
            "prism.graph.render",
            "prism.graph.update_style",
            "prism.graph.export_svg",
            "prism.figure.create",
            "prism.figure.update",
            "prism.figure.export_svg",
            "stats.view", "stats.set_welch", "stats.configure",
            "presets.get", "presets.save", "presets.templates.save", "presets.templates.delete",
            "presets.wb_group", "presets.palette", "presets.settings",
            "reports.methods_text",
            "image.open", "image.set_display", "image.profile", "image.thumbnail",
            "image.profile_recompute", "image.measure_batch", "image.measure_batch_undo", "image.wb_pair_preview",
            "wb_slot.open", "wb_slot.update", "wb_slot.close", "wb_slot.sync_blot", "wb_slot.send_to_prism",
            "wb_notebook.save",
            "export.save_asset",
            "image.roi", "image.measure", "image.send_to_prism",
            "data.import_files", "cck8.state", "cck8.update", "cck8.compute", "cck8.send_to_prism", "table.import_spreadsheets",
            "image.threshold", "image.threshold_mask", "image.transwell_stain_area", "image.particles", "image.calibration", "measurement.point", "measurement.delete",
            "document.view", "document.open", "document.create_blank", "project.import_docx", "document.insert_text", "document.insert_citation",
            "document.citation_style", "document.upgrade_frozen", "references.view", "references.open",
            "references.merge", "history.undo", "history.redo", "files.save_draft", "files.confirm",
            "files.commit", "files.save_as", "files.reload"
        ]
        guard allowed.contains(method) else {
            deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                       "error": ["code": "permission_denied", "message": "此页面不能调用该宿主方法",
                                                 "reason": "method_not_allowed", "recoverable": false,
                                                 "actions": ["none"]]])
            return
        }
        let isWrite = Self.writeMethods.contains(method)
        if isWrite { pendingWrites += 1 }
        bridge.request(id: id, method: method, params: params, timeoutSeconds: method.hasPrefix("cloud.") || method.hasPrefix("updater.") ? 600 : 45) { [weak self] response in
            DispatchQueue.main.async {
                if isWrite, let self = self {
                    self.pendingWrites = max(0, self.pendingWrites - 1)
                }
                if method == "updater.status", let state = self?.transferState,
                   var result = response["result"] as? [String: Any] {
                    result["state"] = state
                    var reply = response
                    reply["result"] = result
                    self?.deliver(id: id, response: reply)
                    return
                }
                if method == "updater.apply", (response["result"] as? [String: Any])?["launched"] as? Bool == true {
                    self?.relaunchDeadline = Date().addingTimeInterval(14)
                }
                self?.deliver(id: id, response: response)
            }
        }
    }

    func openProjectFromMenu() { chooseProjectFolder(id: "menu-open") }
    func newDemoFromMenu() { chooseDemoParent(id: "menu-demo") }
    func saveDraftFromMenu() {
        webView.evaluateJavaScript("window.__menuAction && window.__menuAction('sync-save');", completionHandler: nil)
    }
    func performEditHistory(redo: Bool) {
        let checkEditable = """
        (() => {
          const ae = document.activeElement;
          if (!ae) return false;
          const tag = String(ae.tagName || '').toUpperCase();
          return tag === 'INPUT' || tag === 'TEXTAREA' || Boolean(ae.isContentEditable);
        })()
        """
        webView.evaluateJavaScript(checkEditable) { [weak self] value, _ in
            guard let self = self, !self.disposed else { return }
            if (value as? Bool) == true {
                let sel = redo ? Selector(("redo:")) : Selector(("undo:"))
                NSApp.sendAction(sel, to: nil, from: nil)
            } else {
                let actionName = redo ? "redo" : "undo"
                self.webView.evaluateJavaScript(
                    "window.__menuAction && window.__menuAction('\(actionName)');",
                    completionHandler: nil
                )
            }
        }
    }

    static func extractClipboardImagePngData(from pasteboard: NSPasteboard = .general) -> (Data, String)? {
        if let pngData = pasteboard.data(forType: .png), !pngData.isEmpty {
            return (pngData, "clipboard.png")
        }
        if let tiffData = pasteboard.data(forType: .tiff),
           let rep = NSBitmapImageRep(data: tiffData),
           let pngData = rep.representation(using: .png, properties: [:]),
           !pngData.isEmpty {
            return (pngData, "clipboard.png")
        }
        let imageExts: Set<String> = ["png", "jpg", "jpeg", "tif", "tiff", "bmp", "webp"]
        if let urls = pasteboard.readObjects(forClasses: [NSURL.self],
                                             options: [.urlReadingFileURLsOnly: true]) as? [URL] {
            for url in urls {
                let ext = url.pathExtension.lowercased()
                guard imageExts.contains(ext) else { continue }
                if ext == "png", let raw = try? Data(contentsOf: url), !raw.isEmpty {
                    return (raw, url.lastPathComponent)
                }
                if let img = NSImage(contentsOf: url),
                   let tiff = img.tiffRepresentation,
                   let rep = NSBitmapImageRep(data: tiff),
                   let pngData = rep.representation(using: .png, properties: [:]),
                   !pngData.isEmpty {
                    return (pngData, url.lastPathComponent)
                }
            }
        }
        if let img = NSImage(pasteboard: pasteboard),
           let tiff = img.tiffRepresentation,
           let rep = NSBitmapImageRep(data: tiff),
           let pngData = rep.representation(using: .png, properties: [:]),
           !pngData.isEmpty {
            return (pngData, "clipboard.png")
        }
        return nil
    }

    func performSmartPaste() {
        let checkContext = """
        (() => {
          const ae = document.activeElement;
          if (ae) {
            const tag = String(ae.tagName || '').toUpperCase();
            if (tag === 'INPUT' || tag === 'TEXTAREA' || Boolean(ae.isContentEditable)) return 'editable';
          }
          if (window.__LABARCHIVE_SCENE__ === 'data') return 'prism';
          return 'step1';
        })()
        """
        webView.evaluateJavaScript(checkContext) { [weak self] value, _ in
            guard let self = self, !self.disposed else { return }
            let ctx = (value as? String) ?? "editable"
            guard ctx == "step1",
                  self.currentProjectPath != nil,
                  let (pngData, hint) = Self.extractClipboardImagePngData(from: .general) else {
                NSApp.sendAction(#selector(NSText.paste(_:)), to: nil, from: nil)
                return
            }
            self.importClipboardPng(id: "paste-\(UUID().uuidString)", pngData: pngData, filenameHint: hint, notifyRpc: false)
        }
    }

    private func pasteImageFromClipboard(id: Any) {
        guard currentProjectPath != nil else {
            deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                       "error": ["code": "not_found", "message": "请先打开一个项目再粘贴图片",
                                                 "reason": "project_not_open", "recoverable": true, "actions": ["open"]]])
            return
        }
        guard let (pngData, hint) = Self.extractClipboardImagePngData(from: .general) else {
            deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                       "error": ["code": "not_found", "message": "剪贴板中没有可粘贴的图片",
                                                 "reason": "no_clipboard_image", "recoverable": true, "actions": ["retry"]]])
            return
        }
        importClipboardPng(id: id, pngData: pngData, filenameHint: hint, notifyRpc: true)
    }

    private func importClipboardPng(id: Any, pngData: Data, filenameHint: String, notifyRpc: Bool) {
        pendingWrites += 1
        let params: [String: Any] = [
            "dataBase64": pngData.base64EncodedString(),
            "filenameHint": filenameHint
        ]
        bridge.request(id: id, method: "project.import_image_bytes", params: params.merging(projectLease) { _, v in v }, timeoutSeconds: 45) { [weak self] response in
            DispatchQueue.main.async {
                guard let self = self, !self.disposed else { return }
                self.pendingWrites = max(0, self.pendingWrites - 1)
                self.trackProjectState(response: response)
                if notifyRpc {
                    self.deliver(id: id, response: response)
                }
                if let data = jsonData(response), let json = String(data: data, encoding: .utf8) {
                    self.webView.evaluateJavaScript("window.__imagesImported && window.__imagesImported(\(json));",
                                                    completionHandler: nil)
                }
            }
        }
    }
    func adjustZoom(delta: CGFloat?, reset: Bool = false) {
        if reset {
            webView.pageZoom = 1.0
        } else if let delta = delta {
            webView.pageZoom = max(0.6, min(2.0, (webView.pageZoom + delta)))
        }
    }

    private func validRecentProjects() -> [[String: String]] {
        let raw = UserDefaults.standard.stringArray(forKey: recentProjectsKey) ?? []
        let fmt = DateFormatter()
        fmt.locale = Locale(identifier: "zh_CN")
        fmt.dateFormat = "MM月dd日 HH:mm"
        var out: [[String: String]] = []
        var kept: [String] = []
        for path in raw {
            var isDir: ObjCBool = false
            if FileManager.default.fileExists(atPath: path, isDirectory: &isDir), isDir.boolValue {
                kept.append(path)
                var entry: [String: String] = ["path": path, "name": URL(fileURLWithPath: path).lastPathComponent]
                if let attrs = try? FileManager.default.attributesOfItem(atPath: path),
                   let modDate = attrs[.modificationDate] as? Date {
                    entry["modifiedAt"] = fmt.string(from: modDate)
                }
                out.append(entry)
            }
        }
        if kept.count != raw.count {
            UserDefaults.standard.set(kept, forKey: recentProjectsKey)
        }
        return out
    }

    private func rememberRecentProject(path: String) {
        let std = URL(fileURLWithPath: path).standardizedFileURL.path
        var list = (UserDefaults.standard.stringArray(forKey: recentProjectsKey) ?? []).filter { $0 != std }
        list.insert(std, at: 0)
        if list.count > 6 { list = Array(list.prefix(6)) }
        UserDefaults.standard.set(list, forKey: recentProjectsKey)
    }

    private func recoverBridgeAfterCrash() {
        DispatchQueue.main.async { [weak self] in
            guard let self = self, !self.disposed, !self.recovering else { return }
            self.recovering = true
            let reopenPath = self.currentProjectPath
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let ok = self.bridge.restartIfNeeded()
                guard ok else {
                    DispatchQueue.main.async {
                        self.recovering = false
                        self.evalToast("本地分析服务意外退出且自动重启失败，请重新打开软件")
                    }
                    return
                }
                if let path = reopenPath {
                    self.bridge.request(id: "auto-recover", method: "project.open", params: ["path": path]) {
                        [weak self] resp in
                        DispatchQueue.main.async {
                            guard let self = self else { return }
                            self.recovering = false
                            self.trackProjectState(response: resp)
                            if let data = jsonData(resp), let json = String(data: data, encoding: .utf8) {
                                self.webView.evaluateJavaScript(
                                    "window.__runtimeRecovered && window.__runtimeRecovered(\(json));",
                                    completionHandler: nil
                                )
                            } else {
                                self.evalToast("本地分析服务已自动重启，请重新打开当前项目")
                            }
                        }
                    }
                } else {
                    DispatchQueue.main.async {
                        self.recovering = false
                        self.evalToast("本地分析服务已自动重启")
                    }
                }
            }
        }
    }

    private func evalToast(_ message: String) {
        guard !disposed, let data = jsonData(message), let json = String(data: data, encoding: .utf8) else { return }
        webView.evaluateJavaScript("window.__toast && window.__toast(\(json));", completionHandler: nil)
    }

    private func handleDroppedProjectFolder(path: String) {
        openProject(path: path, id: "drop-open-project")
    }

    private func handleDroppedImages(paths: [String]) {
        guard currentProjectPath != nil else {
            let alert = NSAlert()
            alert.messageText = "尚未打开项目"
            alert.informativeText = "请先打开或新建项目文件夹后再拖入实验图片。"
            alert.addButton(withTitle: "知道了")
            alert.runModal()
            return
        }
        pendingWrites += 1
        bridge.request(id: "drop-import", method: "project.import_images", params: projectLease.merging(["paths": paths]) { _, v in v }) {
            [weak self] response in
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.pendingWrites = max(0, self.pendingWrites - 1)
                guard !self.disposed,
                      let data = jsonData(response), let json = String(data: data, encoding: .utf8) else { return }
                self.trackProjectState(response: response)
                self.webView.evaluateJavaScript("window.__imagesDropped && window.__imagesDropped(\(json));",
                                                completionHandler: nil)
            }
        }
    }

    private func handleDroppedDataFiles(paths: [String]) {
        guard currentProjectPath != nil else {
            let alert = NSAlert()
            alert.alertStyle = .informational
            alert.messageText = "尚未打开项目"
            alert.informativeText = "请先打开或新建项目文件夹后再拖入 Excel / CSV 数据文件。"
            alert.addButton(withTitle: "知道了")
            alert.runModal()
            return
        }
        pendingWrites += 1
        bridge.request(id: "drop-data-import", method: "data.import_files", params: projectLease.merging(["paths": paths, "expandSheets": true]) { _, v in v }) {
            [weak self] response in
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.pendingWrites = max(0, self.pendingWrites - 1)
                guard !self.disposed,
                      let data = jsonData(response), let json = String(data: data, encoding: .utf8) else { return }
                self.trackProjectState(response: response)
                self.webView.evaluateJavaScript("window.__dataFilesDropped && window.__dataFilesDropped(\(json));",
                                                completionHandler: nil)
            }
        }
    }

    private func chooseDataFilesForImport(id: Any, params: [String: Any]) {
        let lease = projectLease
        let panel = NSOpenPanel()
        panel.title = "导入多个 Excel / CSV / TSV 数据文件"
        panel.prompt = "导入数据"
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = true
        var types: [UTType] = [.commaSeparatedText, .tabSeparatedText, .plainText]
        for ext in ["xlsx", "xlsm", "csv", "tsv", "txt"] {
            if let ut = UTType(filenameExtension: ext), !types.contains(ut) {
                types.append(ut)
            }
        }
        panel.allowedContentTypes = types
        panel.begin { [weak self] result in
            guard let self = self else { return }
            guard result == .OK else {
                self.deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                                 "error": ["code": "run_cancelled", "message": "已取消导入数据文件",
                                                           "reason": "user_cancelled", "recoverable": true,
                                                           "actions": ["retry"]]])
                return
            }
            let paths = panel.urls.map { $0.path }
            guard !paths.isEmpty else {
                self.deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                                 "error": ["code": "run_cancelled", "message": "未选择数据文件",
                                                           "reason": "user_cancelled", "recoverable": true,
                                                           "actions": ["retry"]]])
                return
            }
            let mode = params["mode"] as? String ?? "data"
            let rpcMethod = mode == "prism" ? "table.import_spreadsheets" : "data.import_files"
            var rpcParams: [String: Any] = ["paths": paths, "expandSheets": params["expandSheets"] as? Bool ?? true]
            for key in ["batchId", "duplicatePolicy", "saveAsNew"] {
                if let value = params[key] { rpcParams[key] = value }
            }
            if mode == "prism" {
                rpcParams["strategy"] = params["strategy"] as? String ?? "separate"
                if let name = params["tableName"] as? String, !name.isEmpty { rpcParams["tableName"] = name }
                rpcParams["autoAnalyze"] = params["autoAnalyze"] as? Bool ?? true
                rpcParams["autoGraph"] = params["autoGraph"] as? Bool ?? true
                rpcParams["openGraph"] = params["openGraph"] as? Bool ?? false
            } else {
                rpcParams["addToCck8"] = params["addToCck8"] as? Bool ?? false
            }
            self.pendingWrites += 1
            self.bridge.request(id: id, method: rpcMethod, params: rpcParams.merging(lease) { _, id in id }) { [weak self] response in
                DispatchQueue.main.async {
                    if let self = self {
                        self.pendingWrites = max(0, self.pendingWrites - 1)
                    }
                    self?.deliver(id: id, response: response)
                }
            }
        }
    }

    private func chooseProjectFolder(id: Any) {
        let panel = NSOpenPanel()
        panel.title = "打开项目文件夹"
        panel.prompt = "打开项目"
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false
        panel.begin { [weak self] result in
            guard let self = self else { return }
            guard result == .OK, let url = panel.url else {
                self.deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                                 "error": ["code": "run_cancelled", "message": "已取消打开项目",
                                                           "reason": "user_cancelled", "recoverable": true,
                                                           "actions": ["retry"]]])
                return
            }
            self.openProject(path: url.path, id: id)
        }
    }

    private func chooseDemoParent(id: Any) {
        let panel = NSOpenPanel()
        panel.title = "选择示例项目保存位置"
        panel.prompt = "在此处创建"
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false
        panel.begin { [weak self] result in
            guard let self = self else { return }
            guard result == .OK, let url = panel.url else {
                self.deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                                 "error": ["code": "run_cancelled", "message": "已取消新建示例项目",
                                                           "reason": "user_cancelled", "recoverable": true,
                                                           "actions": ["retry"]]])
                return
            }
            self.flushWebBeforeProjectSwitch { [weak self] in
                guard let self = self, !self.disposed else { return }
                self.bridge.request(id: id, method: "project.create_demo", params: ["parent": url.path]) {
                    [weak self] response in
                    DispatchQueue.main.async {
                        self?.deliver(id: id, response: response, projectOpened: true)
                    }
                }
            }
        }
    }

    private func chooseImagesForImport(id: Any) {
        let lease = projectLease
        let panel = NSOpenPanel()
        panel.title = "导入实验图片"
        panel.prompt = "导入图片"
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = true
        panel.allowedContentTypes = [.png, .tiff, .jpeg]
        panel.begin { [weak self] result in
            guard let self = self else { return }
            guard result == .OK else {
                self.deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                                 "error": ["code": "run_cancelled", "message": "已取消导入图片",
                                                           "reason": "user_cancelled", "recoverable": true,
                                                           "actions": ["retry"]]])
                return
            }
            let paths = panel.urls.map { $0.path }
            guard !paths.isEmpty else {
                self.deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                                 "error": ["code": "run_cancelled", "message": "未选择图片",
                                                           "reason": "user_cancelled", "recoverable": true,
                                                           "actions": ["retry"]]])
                return
            }
            self.pendingWrites += 1
            self.bridge.request(id: id, method: "project.import_images", params: lease.merging(["paths": paths]) { _, v in v }) {
                [weak self] response in
                DispatchQueue.main.async {
                    guard let self = self else { return }
                    self.pendingWrites = max(0, self.pendingWrites - 1)
                    guard !self.disposed,
                          let data = jsonData(response), let json = String(data: data, encoding: .utf8) else { return }
                    self.trackProjectState(response: response)
                    self.webView.evaluateJavaScript("window.__imagesImported && window.__imagesImported(\(json));",
                                                    completionHandler: nil)
                }
            }
        }
    }

    private func chooseDocxForImport(id: Any) {
        let lease = projectLease
        let panel = NSOpenPanel()
        panel.title = "导入标准 Word 论文（.docx）"
        panel.prompt = "导入论文"
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        if let docxType = UTType(filenameExtension: "docx") {
            panel.allowedContentTypes = [docxType]
        }
        panel.begin { [weak self] result in
            guard let self = self else { return }
            guard result == .OK, let url = panel.url else {
                self.deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                                 "error": ["code": "run_cancelled", "message": "已取消导入论文",
                                                           "reason": "user_cancelled", "recoverable": true,
                                                           "actions": ["retry"]]])
                return
            }
            self.pendingWrites += 1
            self.bridge.request(id: id, method: "project.import_docx", params: lease.merging(["path": url.path]) { _, v in v }) {
                [weak self] response in
                DispatchQueue.main.async {
                    if let self = self {
                        self.pendingWrites = max(0, self.pendingWrites - 1)
                    }
                    self?.deliver(id: id, response: response, projectOpened: true)
                }
            }
        }
    }

    private func decodeBase64Payload(_ raw: String?) -> Data? {
        guard let raw = raw, !raw.isEmpty else { return nil }
        let cleaned: String
        if raw.hasPrefix("data:"), let idx = raw.firstIndex(of: ",") {
            cleaned = String(raw[raw.index(after: idx)...])
        } else {
            cleaned = raw
        }
        return Data(base64Encoded: cleaned)
    }

    private func copyToClipboard(id: Any, params: [String: Any]) {
        let mode = ((params["mode"] as? String) ?? "bitmap").lowercased()
        let dpi = (params["dpi"] as? Int) ?? ((params["dpi"] as? Double).map { Int($0.rounded()) } ?? 300)
        let pngData = decodeBase64Payload(params["pngBase64"] as? String)
        let svgText = (params["svgText"] as? String) ?? (params["svg"] as? String) ?? ""

        if mode == "vector" {
            guard !svgText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
                deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                           "error": ["code": "validation_failed", "message": "缺少矢量 SVG 内容", "reason": "empty_svg"]])
                return
            }
            let widthMm = CGFloat((params["widthMm"] as? Double) ?? 85.0)
            var aspect = CGFloat((params["aspect"] as? Double) ?? 0.72)
            if let w = params["width"] as? Double, let h = params["height"] as? Double, w > 0, h > 0 {
                aspect = CGFloat(h / w)
            }
            let ptW = max(120, min(1400, widthMm * 72.0 / 25.4))
            let ptH = max(80, min(1400, ptW * max(0.25, min(3.0, aspect))))
            let transparent = (params["transparent"] as? Bool) ?? false
            let exporter = OffscreenPdfExporter(svg: svgText, sizePt: CGSize(width: ptW, height: ptH), transparent: transparent)
            let exportID = UUID()
            self.pdfExporters[exportID] = exporter
            exporter.render { [weak self] result in
                DispatchQueue.main.async {
                    guard let self = self else { return }
                    self.pdfExporters.removeValue(forKey: exportID)
                    let pdfData: Data?
                    if case .success(let d) = result { pdfData = d } else { pdfData = nil }
                    let writeRes = LabArchiveClipboardWriter.write(
                        to: NSPasteboard.general,
                        mode: "vector",
                        pdfData: pdfData,
                        svgText: svgText,
                        pngData: pngData,
                        dpi: dpi
                    )
                    if writeRes.ok {
                        self.deliver(id: id, response: ["id": id, "ok": true, "result": [
                            "copied": true, "mode": "vector", "dpi": dpi,
                            "types": writeRes.types,
                            "pdfBytes": pdfData?.count ?? 0,
                            "svgBytes": svgText.utf8.count,
                            "pngBytes": pngData?.count ?? 0,
                        ], "error": NSNull()])
                    } else {
                        self.deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                                        "error": ["code": "internal_error", "message": "写入矢量剪贴板失败", "reason": "pasteboard_failed"]])
                    }
                }
            }
            return
        }

        guard let png = pngData else {
            deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                       "error": ["code": "validation_failed", "message": "未获取到图像数据", "reason": "empty_png"]])
            return
        }
        let writeRes = LabArchiveClipboardWriter.write(
            to: NSPasteboard.general,
            mode: "bitmap",
            pdfData: nil,
            svgText: nil,
            pngData: png,
            dpi: dpi
        )
        if writeRes.ok {
            deliver(id: id, response: ["id": id, "ok": true, "result": [
                "copied": true, "mode": "bitmap", "dpi": dpi,
                "types": writeRes.types, "bytes": png.count,
            ], "error": NSNull()])
        } else {
            deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                       "error": ["code": "internal_error", "message": "写入系统剪贴板失败", "reason": "pasteboard_failed"]])
        }
    }

    private func copyImageToClipboard(id: Any, params: [String: Any]) {
        var fwd = params
        fwd["mode"] = "bitmap"
        copyToClipboard(id: id, params: fwd)
    }

    private func exportPdfFromSvg(id: Any, params: [String: Any]) {
        guard let svg = params["svg"] as? String, !svg.isEmpty else {
            deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                       "error": ["code": "validation_failed", "message": "缺少图表 SVG 内容", "reason": "empty_svg"]])
            return
        }
        let widthMm = CGFloat((params["widthMm"] as? Double) ?? 85.0)
        let aspect = CGFloat((params["aspect"] as? Double) ?? 0.72)
        let ptW = max(120, min(1400, widthMm * 72.0 / 25.4))
        let ptH = max(80, min(1400, ptW * max(0.25, min(3.0, aspect))))
        let transparent = (params["transparent"] as? Bool) ?? false
        let exporter = OffscreenPdfExporter(svg: svg, sizePt: CGSize(width: ptW, height: ptH), transparent: transparent)
        let exportID = UUID()
        self.pdfExporters[exportID] = exporter
        exporter.render { [weak self] result in
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.pdfExporters.removeValue(forKey: exportID)
                switch result {
                case .success(let data):
                    self.deliver(id: id, response: ["id": id, "ok": true, "result": ["pdfBase64": data.base64EncodedString(), "bytes": data.count], "error": NSNull()])
                case .failure(let err):
                    self.deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                                    "error": ["code": "internal_error", "message": "生成矢量 PDF 失败：" + err.localizedDescription, "reason": "pdf_failed"]])
                }
            }
        }
    }

    private func revealExport(id: Any, params: [String: Any]) {
        guard let proj = currentProjectPath, let rel = params["path"] as? String, !rel.isEmpty,
              rel.hasPrefix("exports/"), !rel.contains("..") else {
            deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                       "error": ["code": "permission_denied", "message": "仅允许在访达中显示当前项目 exports/ 目录内的文件", "reason": "invalid_export_path"]])
            return
        }
        let target = URL(fileURLWithPath: proj).appendingPathComponent(rel).standardizedFileURL
        let allowedRoot = URL(fileURLWithPath: proj).appendingPathComponent("exports").standardizedFileURL.path + "/"
        guard target.path.hasPrefix(allowedRoot), FileManager.default.fileExists(atPath: target.path) else {
            deliver(id: id, response: ["id": id, "ok": false, "result": NSNull(),
                                       "error": ["code": "not_found", "message": "导出文件不存在", "reason": "export_missing"]])
            return
        }
        NSWorkspace.shared.activateFileViewerSelecting([target])
        deliver(id: id, response: ["id": id, "ok": true, "result": ["revealed": true], "error": NSNull()])
    }

    private func flushWebBeforeProjectSwitch(then proceed: @escaping () -> Void) {
        guard !disposed, !switching else { return }
        switching = true
        guard currentProjectPath != nil else { proceed(); return }
        let body = "return window.__flushBeforeProjectSwitch ? await window.__prepareNativeSwitch() : {ok:false};"
        webView.callAsyncJavaScript(body, arguments: [:], in: nil, in: .page) { [weak self] result in
            DispatchQueue.main.async {
                guard let self = self, !self.disposed else { return }
                guard case .success(let value) = result,
                      let report = value as? [String: Any], report["ok"] as? Bool == true,
                      self.pendingWrites == 0 else {
                    self.switching = false
                    self.webView.evaluateJavaScript("document.body.inert=false", completionHandler: nil)
                    self.evalToast("保存尚未完成，保留当前项目和输入，请重试")
                    return
                }
                proceed()
            }
        }
    }

    private func openProject(path: String, id: Any) {
        flushWebBeforeProjectSwitch { [weak self] in
            guard let self = self, !self.disposed else { return }
            self.bridge.request(id: id, method: "project.open", params: ["path": path]) { [weak self] response in
                DispatchQueue.main.async { self?.deliver(id: id, response: response, projectOpened: true) }
            }
        }
    }

    private func trackProjectState(response: [String: Any]) {
        guard (response["ok"] as? Bool) == true, let result = response["result"] as? [String: Any] else { return }
        if let pid = result["projectId"] as? String, let sid = result["projectSessionId"] as? String {
            projectLease = ["projectId": pid, "projectSessionId": sid]
        }
        if let p = result["projectPath"] as? String, !p.isEmpty {
            currentProjectPath = p
            rememberRecentProject(path: p)
        }
        if let stage = result["saveStage"] as? String {
            currentSaveStage = stage
        } else if let stage = result["projectSaveStage"] as? String {
            currentSaveStage = stage
        }
    }

    private func deliver(id: Any, response: [String: Any], projectOpened: Bool = false) {
        if projectOpened { switching = false }
        trackProjectState(response: response)
        guard !disposed, let data = jsonData(response),
              let json = String(data: data, encoding: .utf8) else { return }
        let idText = jsonData(id).flatMap { String(data: $0, encoding: .utf8) } ?? "null"
        let script = projectOpened ? "window.__projectOpened(\(json));" :
            "window.__labReply(\(idText),\(json));"
        webView.evaluateJavaScript(script, completionHandler: nil)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url, url.isFileURL,
              url.standardizedFileURL.path.hasPrefix(webRoot.standardizedFileURL.path + "/") ||
                url.standardizedFileURL == webRoot.appendingPathComponent("app.html").standardizedFileURL else {
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    // Native WKUIDelegate callbacks so JS alerts/confirms render cleanly inside macOS.
    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let alert = NSAlert()
        alert.messageText = "实验档案工作站"
        alert.informativeText = message
        alert.addButton(withTitle: "确定")
        alert.runModal()
        completionHandler()
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = "请确认"
        alert.informativeText = message
        alert.addButton(withTitle: "确定")
        alert.addButton(withTitle: "取消")
        completionHandler(alert.runModal() == .alertFirstButtonReturn)
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String,
                 defaultText: String?, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (String?) -> Void) {
        let alert = NSAlert()
        alert.messageText = prompt
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 260, height: 24))
        field.stringValue = defaultText ?? ""
        alert.accessoryView = field
        alert.addButton(withTitle: "确定")
        alert.addButton(withTitle: "取消")
        let response = alert.runModal()
        completionHandler(response == .alertFirstButtonReturn ? field.stringValue : nil)
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        if closeReady || disposed { return true }
        if currentProjectPath != nil && currentSaveStage == "conflict" {
            let alert = NSAlert()
            alert.messageText = "检测到外部文件冲突"
            alert.informativeText = "项目磁盘原件已被外部修改，建议先另存安全副本或重载原件。确定仍要关闭窗口吗？"
            alert.addButton(withTitle: "继续关闭")
            alert.addButton(withTitle: "取消")
            guard alert.runModal() == .alertFirstButtonReturn else { return false }
        }
        guard currentProjectPath != nil else { return true }
        flushWebBeforeProjectSwitch { [weak self, weak sender] in
            self?.closeReady = true
            sender?.performClose(nil)
        }
        return false
    }

    func dispose() {
        guard !disposed else { return }
        disposed = true
        updates.cancel()
        webView.onFilesDropped = nil
        webView.onDataFilesDropped = nil
        webView.onProjectFolderDropped = nil
        bridge.onUnexpectedExit = nil
        webView.stopLoading()
        webView.navigationDelegate = nil
        webView.uiDelegate = nil
        webView.configuration.userContentController.removeScriptMessageHandler(forName: "labarchive")
        window.contentView = nil
        bridge.shutdown()
    }

    func windowWillClose(_ notification: Notification) { dispose() }
}

final class AppController: NSObject, NSApplicationDelegate {
    private var host: WorkstationWindow?
    private var bridge: PythonBridge?
    private var mainWindow: NSWindow?

    func applicationDidFinishLaunching(_ notification: Notification) {
        let allowMulti = ProcessInfo.processInfo.environment["LABARCHIVE_ALLOW_MULTI_INSTANCE"] == "1"
        if !allowMulti, let bid = Bundle.main.bundleIdentifier {
            let me = ProcessInfo.processInfo.processIdentifier
            let others = NSRunningApplication.runningApplications(withBundleIdentifier: bid)
                .filter { $0.processIdentifier != me && !$0.isTerminated }
            if let existing = others.first {
                if #available(macOS 14, *) {
                    existing.activate(options: [.activateAllWindows])
                } else {
                    existing.activate(options: [.activateAllWindows, .activateIgnoringOtherApps])
                }
                let alert = NSAlert()
                alert.messageText = "实验档案工作站已在运行"
                alert.informativeText = "已为你切回现有窗口，无需重复打开多个实例。"
                alert.addButton(withTitle: "好的")
                alert.runModal()
                NSApp.terminate(nil)
                return
            }
        }
        do {
            guard let resources = Bundle.main.resourceURL else { throw NSError(domain: "LabArchiveHost", code: 5) }
            let webRoot = resources.appendingPathComponent("Web", isDirectory: true)
            let html = webRoot.appendingPathComponent("app.html")
            let htmlData = try Data(contentsOf: html)
            _ = SHA256.hash(data: htmlData)
            let bridge = try PythonBridge(resources: resources)
            self.bridge = bridge
            let controller = WKUserContentController()
            let configuration = WKWebViewConfiguration()
            configuration.userContentController = controller
            let web = WorkstationWebView(frame: .zero, configuration: configuration)
            let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1360, height: 900),
                                  styleMask: [.titled, .closable, .miniaturizable, .resizable],
                                  backing: .buffered, defer: false)
            window.title = "实验档案工作站"
            window.minSize = NSSize(width: 960, height: 680)
            window.center()
            window.setFrameAutosaveName("LabArchiveWorkstationMainWindow")
            window.contentView = web
            let host = WorkstationWindow(window: window, webView: web, webRoot: webRoot, bridge: bridge)
            self.host = host
            window.delegate = host
            web.navigationDelegate = host
            web.uiDelegate = host
            controller.add(host, name: "labarchive")
            window.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
            web.loadFileURL(html, allowingReadAccessTo: webRoot)
            mainWindow = window
            installMenus()
        } catch {
            let alert = NSAlert()
            alert.messageText = "实验档案工作站启动失败"
            alert.informativeText = error.localizedDescription
            alert.runModal()
            NSApp.terminate(nil)
        }
    }

    private func installMenus() {
        let menu = NSMenu()

        // 应用
        let appItem = NSMenuItem()
        menu.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "关于实验档案工作站", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "隐藏实验档案工作站", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "退出实验档案工作站", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu

        // 文件
        let fileItem = NSMenuItem()
        menu.addItem(fileItem)
        let fileMenu = NSMenu(title: "文件")
        let openItem = NSMenuItem(title: "打开项目文件夹…", action: #selector(openProjectMenu), keyEquivalent: "o")
        openItem.target = self
        fileMenu.addItem(openItem)
        let demoItem = NSMenuItem(title: "新建示例项目…", action: #selector(newDemoMenu), keyEquivalent: "")
        demoItem.target = self
        fileMenu.addItem(demoItem)
        fileMenu.addItem(.separator())
        let saveItem = NSMenuItem(title: "立即同步存盘", action: #selector(saveDraftMenu), keyEquivalent: "s")
        saveItem.target = self
        fileMenu.addItem(saveItem)
        fileMenu.addItem(.separator())
        fileMenu.addItem(withTitle: "关闭窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        fileItem.submenu = fileMenu

        // 编辑（文本输入态走 WKWebView 原生撤销/重做，非文本态可靠路由到工作站历史栈）
        let editItem = NSMenuItem()
        menu.addItem(editItem)
        let editMenu = NSMenu(title: "编辑")
        let undoItem = NSMenuItem(title: "撤销", action: #selector(undoMenu), keyEquivalent: "z")
        undoItem.target = self
        editMenu.addItem(undoItem)
        let redoItem = NSMenuItem(title: "重做", action: #selector(redoMenu), keyEquivalent: "Z")
        redoItem.keyEquivalentModifierMask = [.command, .shift]
        redoItem.target = self
        editMenu.addItem(redoItem)
        editMenu.addItem(.separator())
        editMenu.addItem(withTitle: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "复制", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        let pasteItem = NSMenuItem(title: "粘贴", action: #selector(pasteMenu), keyEquivalent: "v")
        pasteItem.target = self
        editMenu.addItem(pasteItem)
        editMenu.addItem(withTitle: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = editMenu

        // 显示
        let viewItem = NSMenuItem()
        menu.addItem(viewItem)
        let viewMenu = NSMenu(title: "显示")
        let zoomIn = NSMenuItem(title: "放大", action: #selector(zoomInMenu), keyEquivalent: "=")
        zoomIn.keyEquivalentModifierMask = [.command]
        zoomIn.target = self
        viewMenu.addItem(zoomIn)
        let zoomOut = NSMenuItem(title: "缩小", action: #selector(zoomOutMenu), keyEquivalent: "-")
        zoomOut.target = self
        viewMenu.addItem(zoomOut)
        let zoomReset = NSMenuItem(title: "实际大小", action: #selector(zoomResetMenu), keyEquivalent: "0")
        zoomReset.target = self
        viewMenu.addItem(zoomReset)
        viewItem.submenu = viewMenu

        // 窗口
        let winItem = NSMenuItem()
        menu.addItem(winItem)
        let winMenu = NSMenu(title: "窗口")
        winMenu.addItem(withTitle: "最小化", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        winMenu.addItem(withTitle: "缩放", action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
        winMenu.addItem(.separator())
        winMenu.addItem(withTitle: "前置全部窗口", action: #selector(NSApplication.arrangeInFront(_:)), keyEquivalent: "")
        winItem.submenu = winMenu

        NSApp.mainMenu = menu
        NSApp.windowsMenu = winMenu
    }

    @objc private func openProjectMenu() { host?.openProjectFromMenu() }
    @objc private func newDemoMenu() { host?.newDemoFromMenu() }
    @objc private func saveDraftMenu() { host?.saveDraftFromMenu() }
    @objc private func undoMenu() { host?.performEditHistory(redo: false) }
    @objc private func redoMenu() { host?.performEditHistory(redo: true) }
    @objc private func pasteMenu() { host?.performSmartPaste() }
    @objc private func zoomInMenu() { host?.adjustZoom(delta: 0.1) }
    @objc private func zoomOutMenu() { host?.adjustZoom(delta: -0.1) }
    @objc private func zoomResetMenu() { host?.adjustZoom(delta: nil, reset: true) }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if let window = mainWindow, let host = host, !host.windowShouldClose(window) {
            return .terminateCancel
        }
        return .terminateNow
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) {
        host?.dispose()
        bridge?.shutdown()
    }
}

private final class OffscreenPdfExporter: NSObject, WKNavigationDelegate {
    private let webView: WKWebView
    private let svg: String
    private let sizePt: CGSize
    private let transparent: Bool
    private var completion: ((Result<Data, Error>) -> Void)?

    init(svg: String, sizePt: CGSize, transparent: Bool = false) {
        self.svg = svg
        self.sizePt = sizePt
        self.transparent = transparent
        let config = WKWebViewConfiguration()
        self.webView = WKWebView(frame: CGRect(origin: .zero, size: sizePt), configuration: config)
        super.init()
        if transparent {
            self.webView.setValue(false, forKey: "drawsBackground")
        }
        self.webView.navigationDelegate = self
    }

    func render(completion: @escaping (Result<Data, Error>) -> Void) {
        self.completion = completion
        let bg = transparent ? "transparent" : "#ffffff"
        let html = """
        <!doctype html><html><head><meta charset="utf-8"><style>
        html,body{margin:0;padding:0;background:\(bg);width:\(sizePt.width)px;height:\(sizePt.height)px;overflow:hidden}
        svg{display:block;width:100%;height:100%}
        </style></head><body>\(svg)</body></html>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        let cfg = WKPDFConfiguration()
        cfg.rect = CGRect(origin: .zero, size: sizePt)
        webView.createPDF(configuration: cfg) { [weak self] result in
            guard let self = self else { return }
            let done = self.completion
            self.completion = nil
            done?(result)
        }
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        let done = self.completion
        self.completion = nil
        done?(.failure(error))
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        let done = self.completion
        self.completion = nil
        done?(.failure(error))
    }
}

@main
enum WorkstationMain {
    static func main() {
        let app = NSApplication.shared
        let delegate = AppController()
        app.delegate = delegate
        app.setActivationPolicy(.regular)
        withExtendedLifetime(delegate) { app.run() }
    }
}
