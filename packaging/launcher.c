#define _GNU_SOURCE
/* The first part of the setup file. It unpacks what follows it into a temporary folder in the
 * user's home, runs AppRun there and cleans up. It needs nothing but tar and gzip.
 * File layout: this program, a .tar.gz, and the length of this program as 16 hex digits. */
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

static char dir[PATH_MAX];

static int run(char *const argv[])
{
    pid_t pid = fork();
    int status;
    if (pid == 0) {
        /* Ignored signals would stay ignored in the new program. */
        signal(SIGINT, SIG_DFL);
        signal(SIGTERM, SIG_DFL);
        signal(SIGPIPE, SIG_DFL);
        execvp(argv[0], argv);
        _exit(127);
    }
    if (pid < 0)
        return 127;
    while (waitpid(pid, &status, 0) < 0)
        if (errno != EINTR)
            return 127;
    return WIFEXITED(status) ? WEXITSTATUS(status) : 126;
}

static void clean(void)
{
    char *rm[] = {"rm", "-rf", dir, NULL};
    if (dir[0])
        run(rm);
}

/* Double-clicked files have no terminal, so show problems in a window. */
static int fail(const char *text)
{
    char *kde[] = {"kdialog", "--error", (char *)text, NULL};
    char *gtk[] = {"zenity", "--error", "--no-markup", "--text", (char *)text, NULL};
    char *old[] = {"xmessage", (char *)text, NULL};
    fprintf(stderr, "%s\n", text);
    if (getenv("DISPLAY") || getenv("WAYLAND_DISPLAY"))
        if (run(kde) == 127 && run(gtk) == 127)
            run(old);
    clean();
    return 1;
}

int main(int argc, char **argv)
{
    char tail[17] = "", path[PATH_MAX + 16], buffer[65536];
    const char *cache = getenv("XDG_CACHE_HOME"), *home = getenv("HOME");
    int self = open("/proc/self/exe", O_RDONLY | O_CLOEXEC), pipes[2], status, code;
    off_t end = self < 0 ? -1 : lseek(self, -16, SEEK_END), at;

    if (end < 0 || pread(self, tail, 16, end) != 16 || (at = strtoll(tail, NULL, 16)) <= 0)
        return fail("This file is damaged. Please download it again.");
    if (cache && *cache)
        snprintf(dir, sizeof dir, "%s", cache);
    else
        snprintf(dir, sizeof dir, "%s/.cache", home ? home : "/tmp");
    mkdir(dir, 0700);
    if (strlen(dir) > PATH_MAX - 40)
        return dir[0] = 0, fail("The home folder has too long a name.");
    strcat(dir, "/hyperx-setup-XXXXXX");
    if (!mkdtemp(dir))
        return dir[0] = 0, fail("Could not write to the home folder.");

    signal(SIGPIPE, SIG_IGN);
    if (pipe2(pipes, O_CLOEXEC))
        return fail(strerror(errno));
    pid_t pid = fork();
    if (pid == 0) {
        signal(SIGPIPE, SIG_DFL);
        dup2(pipes[0], 0);
        execlp("tar", "tar", "-xzf", "-", "-C", dir, (char *)NULL);
        _exit(127);
    }
    close(pipes[0]);
    lseek(self, at, SEEK_SET);
    for (off_t left = end - at; left > 0;) {
        ssize_t n = read(self, buffer, left < (off_t)sizeof buffer ? (size_t)left : sizeof buffer);
        if (n <= 0 || write(pipes[1], buffer, n) != n)
            break;
        left -= n;
    }
    close(pipes[1]);
    if (pid < 0 || waitpid(pid, &status, 0) < 0 || status)
        return fail("Could not unpack the setup. Is there enough free space (200 MB)?");

    snprintf(path, sizeof path, "%s/AppRun", dir);
    argv[0] = path;
    signal(SIGINT, SIG_IGN);
    signal(SIGTERM, SIG_IGN);
    code = run(argv);
    if (code)
        return fail("The setup window could not be opened.");
    clean();
    return 0;
}
