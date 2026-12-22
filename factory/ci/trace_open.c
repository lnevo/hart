// LD_PRELOAD shim for factory/ci/trace_tests.py: each process writes the files it opens and the program it runs to
// $HART_TRACE_DIR/<pid>.log, one line each, fields split by a tab:
//   P <ppid>                  the first line of each program image the process runs
//   E <cwd> <argv...>         the image's command line (/proc/self/cmdline), argv split by \x1f
//   O <path>                  a file opened for reading (a relative path joined to the cwd or the dirfd)
//   D <path>                  a folder opened for listing
// The exec and spawn wrappers put LD_PRELOAD and HART_TRACE_DIR back into an environment a caller built without
// them, so a test that runs a script with env={...} is still traced. They log nothing and write no static: CPython
// may call execve in a vfork child, which shares the parent's memory. Linux and glibc only (the Windows box's WSL).
#define _GNU_SOURCE
#include <dirent.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <limits.h>
#include <spawn.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

extern char **environ;

static int log_fd = -1;
static pid_t log_pid = 0;
static dev_t log_dev;
static ino_t log_ino;
static char keep_preload[PATH_MAX + 16];
static char keep_dir[PATH_MAX + 16];
static __typeof__(execve) *real_execve;
static __typeof__(execvpe) *real_execvpe;
static __typeof__(posix_spawn) *real_spawn;
static __typeof__(posix_spawnp) *real_spawnp;

static int log_ok(void) {
    // why: a process that closed every fd may have reused the number for another file; write only to our own log
    struct stat st;
    return log_fd >= 0 && log_pid == getpid() && fstat(log_fd, &st) == 0 && st.st_dev == log_dev &&
           st.st_ino == log_ino;
}

static void emit(const char *line, size_t n) {
    if (!log_ok()) {
        if (!keep_dir[0]) return;
        char path[PATH_MAX + 32];
        snprintf(path, sizeof path, "%s/%d.log", keep_dir + strlen("HART_TRACE_DIR="), (int)getpid());
        int fd = (int)syscall(SYS_openat, AT_FDCWD, path, O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);
        struct stat st;
        if (fd < 0 || fstat(fd, &st) != 0) return;
        log_fd = fd, log_pid = getpid(), log_dev = st.st_dev, log_ino = st.st_ino;
        char head[64];
        int m = snprintf(head, sizeof head, "P\t%d\n", (int)getppid());
        if (write(log_fd, head, (size_t)m) < 0) return;
    }
    if (write(log_fd, line, n) < 0) return;
}

__attribute__((constructor)) static void trace_init(void) {
    const char *p = getenv("LD_PRELOAD"), *d = getenv("HART_TRACE_DIR");
    if (p) snprintf(keep_preload, sizeof keep_preload, "LD_PRELOAD=%s", p);
    if (d) snprintf(keep_dir, sizeof keep_dir, "HART_TRACE_DIR=%s", d);
    real_execve = (__typeof__(execve) *)dlsym(RTLD_NEXT, "execve");
    real_execvpe = (__typeof__(execvpe) *)dlsym(RTLD_NEXT, "execvpe");
    real_spawn = (__typeof__(posix_spawn) *)dlsym(RTLD_NEXT, "posix_spawn");
    real_spawnp = (__typeof__(posix_spawnp) *)dlsym(RTLD_NEXT, "posix_spawnp");
    if (!d) return;
    char line[16384], cwd[PATH_MAX];
    if (!getcwd(cwd, sizeof cwd)) cwd[0] = 0;
    int n = snprintf(line, sizeof line, "E\t%s\t", cwd);
    int fd = (int)syscall(SYS_openat, AT_FDCWD, "/proc/self/cmdline", O_RDONLY | O_CLOEXEC);
    if (fd >= 0) {
        ssize_t k = read(fd, line + n, sizeof line - (size_t)n - 2);
        close(fd);
        for (ssize_t i = 0; i < k; i++)
            if (line[n + i] == 0 || line[n + i] == '\n' || line[n + i] == '\t') line[n + i] = '\x1f';
        n += k > 0 ? (int)k : 0;
        while (n > 0 && line[n - 1] == '\x1f') n--;
    }
    line[n++] = '\n';
    emit(line, (size_t)n);
}

static void absolute(int dirfd, const char *path, char *out, size_t size) {
    char base[PATH_MAX] = "";
    if (path[0] != '/') {
        if (dirfd == AT_FDCWD) {
            if (!getcwd(base, sizeof base)) base[0] = 0;
        } else {
            char link[64];
            snprintf(link, sizeof link, "/proc/self/fd/%d", dirfd);
            ssize_t k = readlink(link, base, sizeof base - 1);
            base[k > 0 ? k : 0] = 0;
        }
    }
    snprintf(out, size, "%s%s%s", base, base[0] ? "/" : "", path);
}

static void note_open(int dirfd, const char *path, int flags, int ok) {
    if (!ok || !path || (flags & O_ACCMODE) == O_WRONLY) return;
    char abs[PATH_MAX * 2], line[PATH_MAX * 2 + 8];
    absolute(dirfd, path, abs, sizeof abs);
    int n = snprintf(line, sizeof line, "%c\t%s\n", (flags & O_DIRECTORY) ? 'D' : 'O', abs);
    if (n > 0 && (size_t)n < sizeof line) emit(line, (size_t)n);
}

static char **with_trace(char *const envp[], char **buf, size_t cap) {
    int has_p = 0, has_d = 0;
    size_t n = 0;
    for (; envp && envp[n]; n++) {
        if (!strncmp(envp[n], "LD_PRELOAD=", 11)) has_p = 1;
        if (!strncmp(envp[n], "HART_TRACE_DIR=", 15)) has_d = 1;
    }
    if (((has_p || !keep_preload[0]) && (has_d || !keep_dir[0])) || n + 3 > cap) return (char **)envp;
    for (size_t i = 0; i < n; i++) buf[i] = envp[i];
    if (!has_p && keep_preload[0]) buf[n++] = keep_preload;
    if (!has_d && keep_dir[0]) buf[n++] = keep_dir;
    buf[n] = NULL;
    return buf;
}

#define REAL(name) static __typeof__(name) *real; if (!real) real = (__typeof__(name) *)dlsym(RTLD_NEXT, #name)
#define MODE_ARG(flags) mode_t mode = 0; if ((flags) & (O_CREAT | O_TMPFILE)) { va_list ap; va_start(ap, flags); \
    mode = va_arg(ap, mode_t); va_end(ap); }

int open(const char *path, int flags, ...) { REAL(open); MODE_ARG(flags); int r = real(path, flags, mode);
    note_open(AT_FDCWD, path, flags, r >= 0); return r; }
int open64(const char *path, int flags, ...) { REAL(open64); MODE_ARG(flags); int r = real(path, flags, mode);
    note_open(AT_FDCWD, path, flags, r >= 0); return r; }
int openat(int fd, const char *path, int flags, ...) { REAL(openat); MODE_ARG(flags);
    int r = real(fd, path, flags, mode); note_open(fd, path, flags, r >= 0); return r; }
int openat64(int fd, const char *path, int flags, ...) { REAL(openat64); MODE_ARG(flags);
    int r = real(fd, path, flags, mode); note_open(fd, path, flags, r >= 0); return r; }
int __open_2(const char *path, int flags) { REAL(__open_2); int r = real(path, flags);
    note_open(AT_FDCWD, path, flags, r >= 0); return r; }
int __open64_2(const char *path, int flags) { REAL(__open64_2); int r = real(path, flags);
    note_open(AT_FDCWD, path, flags, r >= 0); return r; }
int __openat_2(int fd, const char *path, int flags) { REAL(__openat_2); int r = real(fd, path, flags);
    note_open(fd, path, flags, r >= 0); return r; }
int __openat64_2(int fd, const char *path, int flags) { REAL(__openat64_2); int r = real(fd, path, flags);
    note_open(fd, path, flags, r >= 0); return r; }

static int fopen_flags(const char *mode) { return strchr(mode, 'r') || strchr(mode, '+') ? O_RDONLY : O_WRONLY; }
FILE *fopen(const char *path, const char *mode) { REAL(fopen); FILE *r = real(path, mode);
    note_open(AT_FDCWD, path, fopen_flags(mode), r != NULL); return r; }
FILE *fopen64(const char *path, const char *mode) { REAL(fopen64); FILE *r = real(path, mode);
    note_open(AT_FDCWD, path, fopen_flags(mode), r != NULL); return r; }
DIR *opendir(const char *path) { REAL(opendir); DIR *r = real(path);
    note_open(AT_FDCWD, path, O_RDONLY | O_DIRECTORY, r != NULL); return r; }

int execve(const char *path, char *const argv[], char *const envp[]) {
    char *buf[4096];
    return real_execve(path, argv, with_trace(envp, buf, 4096));
}
int execv(const char *path, char *const argv[]) { return execve(path, argv, environ); }
int execvpe(const char *file, char *const argv[], char *const envp[]) {
    char *buf[4096];
    return real_execvpe(file, argv, with_trace(envp, buf, 4096));
}
int execvp(const char *file, char *const argv[]) { return execvpe(file, argv, environ); }
int posix_spawn(pid_t *pid, const char *path, const posix_spawn_file_actions_t *fa, const posix_spawnattr_t *at,
                char *const argv[], char *const envp[]) {
    char *buf[4096];
    return real_spawn(pid, path, fa, at, argv, with_trace(envp, buf, 4096));
}
int posix_spawnp(pid_t *pid, const char *file, const posix_spawn_file_actions_t *fa, const posix_spawnattr_t *at,
                 char *const argv[], char *const envp[]) {
    char *buf[4096];
    return real_spawnp(pid, file, fa, at, argv, with_trace(envp, buf, 4096));
}
