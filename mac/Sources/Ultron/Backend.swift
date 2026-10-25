import Foundation

/// Owns (or attaches to) the Ultron backend: talker/run.sh, which serves http://localhost:7860.
final class Backend {
    enum Status { case starting, running, attached, stopped, failed }

    static let url = URL(string: "http://localhost:7860/")!
    static let logURL = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Logs/Ultron/backend.log")

    private(set) var status = Status.stopped { didSet { onChange?() } }
    var onChange: (() -> Void)?
    /// Server answers: load or reload the page.
    var onReady: (() -> Void)?

    private var pid: pid_t = 0
    private var wanted = false
    private var starts: [Date] = []
    /// 1.4: a backend that stops answering (hung, not exited) is restarted too: 3 missed checks, 30 s apart.
    private var watchdog: Timer?
    private var misses = 0

    var repo: String {
        UserDefaults.standard.string(forKey: "repoPath")
            ?? (Bundle.main.object(forInfoDictionaryKey: "UltronRepoPath") as? String) ?? ""
    }

    /// True when the app owns the process (and so may stop it).
    var owned: Bool { pid != 0 }

    func start() {
        wanted = true
        status = .starting
        ping { up in
            guard self.wanted else { return }
            if up { self.status = .attached; self.onReady?() } else { self.spawn() }
        }
    }

    func stop() {
        wanted = false
        watchdog?.invalidate()
        watchdog = nil
        if pid != 0 {
            note("stopping backend (group \(pid))")
            // SIGTERM the whole group (run.sh, llama-server, bot.py); SIGKILL after 3 s.
            let group = pid
            kill(-group, SIGTERM)
            let deadline = Date().addingTimeInterval(3)
            while Date() < deadline {
                waitpid(group, nil, WNOHANG)
                if kill(-group, 0) != 0 { break }
                usleep(50_000)
            }
            if kill(-group, 0) == 0 { kill(-group, SIGKILL); waitpid(group, nil, 0) }
            pid = 0
        }
        status = .stopped
    }

    func restart() {
        stop()
        start()
    }

    private func spawn() {
        // At most 3 starts a minute, else give up and show "Ultron stopped".
        starts = starts.filter { -$0.timeIntervalSinceNow < 60 }
        if starts.count >= 3 { wanted = false; status = .failed; note("gave up: 3 starts in a minute"); return }
        starts.append(Date())

        try? FileManager.default.createDirectory(at: Self.logURL.deletingLastPathComponent(),
                                                 withIntermediateDirectories: true)
        let log = open(Self.logURL.path, O_WRONLY | O_CREAT | O_APPEND, 0o644)
        var fa: posix_spawn_file_actions_t?
        posix_spawn_file_actions_init(&fa)
        posix_spawn_file_actions_addopen(&fa, 0, "/dev/null", O_RDONLY, 0)
        posix_spawn_file_actions_adddup2(&fa, log, 1)
        posix_spawn_file_actions_adddup2(&fa, log, 2)
        posix_spawn_file_actions_addclose(&fa, log)
        posix_spawn_file_actions_addchdir(&fa, repo + "/talker")
        var attr: posix_spawnattr_t?
        posix_spawnattr_init(&attr)
        posix_spawnattr_setflags(&attr, Int16(POSIX_SPAWN_SETPGROUP))
        posix_spawnattr_setpgroup(&attr, 0)  // new group, pgid = child pid

        // Apps started from Finder have a bare PATH; llama-server usually lives in Homebrew.
        var env = ProcessInfo.processInfo.environment
        // ~/.local/bin holds `claude` (the Legion's workers) and `uv`.
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        env["PATH"] = "\(home)/.local/bin:/opt/homebrew/bin:/usr/local/bin:" + (env["PATH"] ?? "/usr/bin:/bin")
        let envp = env.map { strdup("\($0.key)=\($0.value)") } + [nil]
        let script = repo + "/talker/run.sh"
        let argv = [strdup(script), nil]
        var child: pid_t = 0
        let rc = posix_spawn(&child, script, &fa, &attr, argv, envp)
        close(log)
        posix_spawn_file_actions_destroy(&fa)
        posix_spawnattr_destroy(&attr)
        (envp + argv).forEach { free($0) }
        guard rc == 0 else { wanted = false; status = .failed; return }

        pid = child
        note("started backend, pid \(child)")
        // A blocking wait on its own thread: the plain, reliable way to learn the child exited.
        Thread.detachNewThread { [weak self] in
            var st: Int32 = 0
            waitpid(child, &st, 0)
            DispatchQueue.main.async { self?.exited(child) }
        }
        waitUntilUp()
    }

    private func exited(_ child: pid_t) {
        guard child == pid else { return }  // an old child we already stopped on purpose
        kill(-child, SIGTERM)  // sweep leftovers of the group
        pid = 0
        note("backend exited\(wanted ? ", restarting in 2 s" : "")")
        guard wanted else { return }
        status = .starting
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { if self.wanted && self.pid == 0 { self.spawn() } }
    }

    private func waitUntilUp() {
        ping { up in
            guard self.wanted, self.pid != 0 else { return }
            if up { self.status = .running; self.onReady?(); self.watch() }
            else { DispatchQueue.main.asyncAfter(deadline: .now() + 1) { self.waitUntilUp() } }
        }
    }

    /// Every 30 s while the app owns a running backend: ping it; after 3 misses in a row, restart it.
    private func watch() {
        watchdog?.invalidate()
        misses = 0
        watchdog = Timer.scheduledTimer(withTimeInterval: 30, repeats: true) { [weak self] _ in self?.checkAlive() }
    }

    private func checkAlive() {
        guard wanted, owned, status == .running else { return }
        ping(timeout: 5) { up in
            guard self.wanted, self.owned, self.status == .running else { return }
            self.misses = up ? 0 : self.misses + 1
            if self.misses >= 3 {
                self.note("backend not answering for 90 s, restarting")
                self.misses = 0
                self.restart()
            }
        }
    }

    /// App events go into the same log as the backend, marked [app].
    func note(_ s: String) {
        guard let h = FileHandle(forWritingAtPath: Self.logURL.path) else { return }
        h.seekToEndOfFile()
        h.write("[app] \(Date()) \(s)\n".data(using: .utf8)!)
        try? h.close()
    }

    private func ping(timeout: TimeInterval = 1, _ done: @escaping (Bool) -> Void) {
        var req = URLRequest(url: Self.url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: timeout)
        req.httpMethod = "GET"
        URLSession.shared.dataTask(with: req) { _, resp, _ in
            DispatchQueue.main.async { done(resp != nil) }
        }.resume()
    }
}
