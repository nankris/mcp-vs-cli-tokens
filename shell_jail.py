"""Linux/Debian shell backend. Trusted setup runs separately from model code."""
import ctypes
import errno
import functools
import os
from pathlib import Path
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile

BIN = Path('/usr/bin')
COMMANDS = ('bash cat ls head tail wc grep sort uniq cut awk find jq diff sed python3 '
            'mv rm cp mkdir rmdir touch tr paste xargs tee printf echo seq rev tac '
            'basename dirname stat du date comm join cmp split nl expr true false '
            'sleep yes timeout env readlink realpath id whoami chmod').split()
UID = 65534


@functools.lru_cache(maxsize=1)
def runtime():
    # Only immutable system tools, their shared libraries and the distro stdlib.
    # No host mounts, /proc, credentials, devices or site packages.
    if sys.platform != 'linux' or os.geteuid() != 0:
        raise RuntimeError('cli-unrestricted requires a disposable Debian/Ubuntu Linux runtime with chroot privileges')
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name) / "jail"
    root.mkdir()
    root.chmod(0o755)
    (root / 'usr/bin').mkdir(parents=True)
    (root / 'bin').symlink_to('usr/bin')
    (root / 'usr/bin/sh').symlink_to('bash')
    (root / 'dev').mkdir()
    (root / 'dev/null').touch(mode=0o444)
    version = subprocess.check_output([BIN/'python3', '-ISc', 'import sys; print(sys.version_info.minor)'], text=True).strip()
    stdlib = Path('/usr/lib') / f'python3.{version}'
    shutil.copytree(stdlib, root / stdlib.relative_to('/'),
                    ignore=shutil.ignore_patterns('__pycache__', 'site-packages', 'dist-packages'))
    binaries = [BIN / cmd for cmd in COMMANDS]
    for binary in binaries:
        shutil.copy2(binary, root / 'usr/bin' / binary.name)
    libs = subprocess.check_output([BIN/'ldd', *binaries, *stdlib.glob('lib-dynload/*.so')],
                                   text=True, env={'PATH': '/usr/bin', 'LC_ALL': 'C'})
    for path in set(re.findall(r'(/[^\s]+) \(0x', libs)):
        target = root / path[1:]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    return tmp


def enter(root, command):
    # Called only in a fresh single-threaded helper with closed inherited FDs.
    sec = ctypes.CDLL('libseccomp.so.2')
    sec.seccomp_init.restype = ctypes.c_void_p
    sec.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    sec.seccomp_load.argtypes = [ctypes.c_void_p]
    os.chroot(root)
    os.chdir('/work')
    os.setgroups([])
    os.setgid(UID)
    os.setuid(UID)
    for limit, value in [(resource.RLIMIT_CPU, 4), (resource.RLIMIT_AS, 256 << 20),
                         (resource.RLIMIT_FSIZE, 2 << 20), (resource.RLIMIT_NPROC, 32),
                         (resource.RLIMIT_NOFILE, 64), (resource.RLIMIT_CORE, 0)]:
        resource.setrlimit(limit, (value, value))
    # Default deny. In particular no sockets, signalling other processes,
    # ptrace, mounts, symlink/hardlink creation, devices or process group changes.
    ctx = sec.seccomp_init(0x50000 | errno.EPERM)
    if not ctx:
        raise RuntimeError('seccomp initialization failed')
    allowed = """
        read write readv writev pread64 pwrite64 close close_range lseek fcntl
        open openat stat lstat fstat newfstatat statx statfs fstatfs access faccessat faccessat2
        getdents getdents64 readlink readlinkat getcwd chdir fchdir
        mkdir mkdirat rmdir rename renameat renameat2 unlink unlinkat truncate
        ftruncate chmod fchmod fchmodat fchown utimensat utimes fsync fdatasync
        sendfile copy_file_range splice dup dup2 dup3 pipe pipe2 ioctl
        poll ppoll select pselect6 epoll_create1 epoll_ctl epoll_wait
        mmap mprotect munmap mremap madvise brk arch_prctl
        rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack rt_sigsuspend
        rt_sigpending rt_sigtimedwait alarm setitimer getitimer
        getpid getppid gettid getpgrp getpgid getsid getuid geteuid getgid getegid
        getgroups getresuid getresgid uname sysinfo umask getrandom
        getrlimit prlimit64 getrusage times time gettimeofday clock_gettime
        clock_getres clock_nanosleep nanosleep sched_getaffinity sched_yield
        set_tid_address set_robust_list rseq futex restart_syscall
        fork vfork execve wait4 waitid exit exit_group
    """
    for name in allowed.split():
        number = sec.seccomp_syscall_resolve_name(name.encode())
        if number >= 0 and sec.seccomp_rule_add(ctx, 0x7fff0000, number, 0):
            raise RuntimeError('seccomp rule failed: ' + name)
    # Permit only fork-like clone calls (no namespaces or shared process state).
    class Compare(ctypes.Structure):
        _fields_ = [('arg', ctypes.c_uint), ('op', ctypes.c_int),
                    ('mask', ctypes.c_uint64), ('value', ctypes.c_uint64)]
    # SCMP_CMP_MASKED_EQ. glibc fork also sets CHILD_SETTID and CHILD_CLEARTID.
    flags = Compare(0, 7, ~(0x01000000 | 0x00200000), signal.SIGCHLD)
    sec.seccomp_rule_add_array.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int,
                                          ctypes.c_uint, ctypes.POINTER(Compare)]
    if sec.seccomp_rule_add_array(ctx, 0x7fff0000, sec.seccomp_syscall_resolve_name(b'clone'),
                                  1, ctypes.byref(flags)):
        raise RuntimeError('seccomp fork rule failed')
    # GNU sed probes ACL support during in-place edits. Report an unsupported
    # filesystem so it preserves standard mode bits without copying xattrs.
    for name in (b'fgetxattr', b'getxattr', b'fsetxattr', b'setxattr'):
        if sec.seccomp_rule_add(ctx, 0x50000 | errno.ENOTSUP, sec.seccomp_syscall_resolve_name(name), 0):
            raise RuntimeError('seccomp xattr rule failed')
    # Let glibc fall back to clone on kernels with clone3.
    if sec.seccomp_rule_add(ctx, 0x50000 | errno.ENOSYS, sec.seccomp_syscall_resolve_name(b'clone3'), 0):
        raise RuntimeError('seccomp clone3 rule failed')
    if sec.seccomp_load(ctx):
        raise RuntimeError('seccomp load failed')
    os.execve('/bin/bash', ['bash', '--noprofile', '--norc', '-c', command],
              {'PATH': '/usr/bin:/bin', 'HOME': '/work', 'TMPDIR': '/work',
               'LC_ALL': 'C', 'PYTHONUTF8': '1', 'PYTHONDONTWRITEBYTECODE': '1'})


def run_shell(sandbox_path, command, limit):
    """Serial runner. Stage only regular fixture files and persist tool mutations."""
    root = Path(runtime().name) / 'jail'
    work = root / 'work'
    for path in sandbox_path.rglob('*'):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError('Unsupported sandbox entry')
    try:
        shutil.copytree(sandbox_path, work)
        for path in [work, *work.rglob('*')]:
            os.chown(path, UID, UID)
        with tempfile.TemporaryFile() as out:
            proc = subprocess.Popen([sys.executable, '-I', '-S', __file__, root, command],
                                    cwd=work, env={}, stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=subprocess.STDOUT, start_new_session=True)
            try:
                status = proc.wait(timeout=5)
            except subprocess.TimeoutExpired as exc:
                raise TimeoutError('Tool exceeded 5 seconds') from exc
            finally:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
            out.seek(0)
            result = out.read(limit * 4).decode(errors='replace')
        entries = list(work.rglob('*'))
        # Discard special permission bits before host-owned files are created.
        for path in entries:
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                raise ValueError('Unsupported shell output')
            path.chmod(0o755 if path.is_dir() else 0o644)
        work.chmod(0o755)
        if len(entries) > 512 or sum(p.stat().st_size for p in entries) > 8 << 20:
            raise ValueError('Sandbox output exceeds fixture limits')
        for path in sandbox_path.iterdir():
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        shutil.copytree(work, sandbox_path, dirs_exist_ok=True)
        return status, result
    finally:
        if work.exists():
            shutil.rmtree(work)


def preflight():
    with tempfile.TemporaryDirectory() as tmp:
        status, output = run_shell(Path(tmp), '''set -e
echo '{"v": 42}' | jq .v | awk '{print $1}' | sed 's/2/3/' > out
diff out out
python3 -c 'print(int(open("out").read()) - 1)' ''', 2000)
        if status or output.strip() != '42':
            raise RuntimeError(f'Shell isolation preflight failed: {status} {output}')


if __name__ == '__main__':
    enter(*sys.argv[1:])
