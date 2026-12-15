#!/usr/bin/env python3
"""Prove the bundled preview worker receives its socket. No screen queries."""
import os
import socket
import subprocess
import sys


def probe(command):
    parent, child = socket.socketpair()
    with parent, child:
        fd = child.fileno()
        args = [*command, '--dp-layout-preview', str(fd)]
        process = subprocess.Popen(args, pass_fds=(fd,), close_fds=True,
                                   env=dict(os.environ, DPTOUCH_SELFTEST_WINDOW='exit'))
        child.close()
        try:
            parent.settimeout(10)
            parent.sendall(bytes(9))  # reserved no-display probe
            if parent.recv(1) != b'P' or process.wait(timeout=10) != 0:
                raise RuntimeError("The temporary layout worker did not acknowledge the probe")
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
    print("PASS: isolated layout worker socket and startup, no display access")


if __name__ == '__main__':
    probe(sys.argv[1:] or [sys.executable, 'src/dptouch.py'])
