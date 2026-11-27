"""Robot Framework library: run CLI commands on network nodes over SSH (paramiko).

Plain Python class (no robot imports) so it can be unit tested without Robot.
paramiko is imported lazily, so suites that never connect do not need it.
"""
import logging

logger = logging.getLogger(__name__)


class CliLibrary:
    ROBOT_LIBRARY_SCOPE = "SUITE"
    ROBOT_LIBRARY_VERSION = "1.0"

    def __init__(self):
        self._client = None

    def connect_to_node(self, host, username, password=None, key_file=None,
                        port=22, timeout=10, trust_unknown_host=False):
        """Open an SSH connection. Unknown host keys are rejected unless
        ``trust_unknown_host`` is true (lab use only)."""
        import paramiko

        client = paramiko.SSHClient()
        client.load_system_host_keys()
        if str(trust_unknown_host).lower() == "true":
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        else:
            client.set_missing_host_key_policy(paramiko.RejectPolicy())
        client.connect(
            hostname=host,
            port=int(port),
            username=username,
            password=password or None,
            key_filename=key_file or None,
            timeout=float(timeout),
        )
        self._client = client
        logger.info("Connected to %s:%s as %s", host, port, username)

    def run_remote_command(self, command, timeout=30, expected_rc=0):
        """Run ``command`` and return its stdout. Fails if the exit code is not
        ``expected_rc`` (use ``any`` to skip the check)."""
        if self._client is None:
            raise AssertionError("Not connected. Call 'Connect To Node' first.")
        _stdin, stdout, stderr = self._client.exec_command(command, timeout=float(timeout))
        out = stdout.read().decode(errors="replace")
        err = stderr.read().decode(errors="replace")
        rc = stdout.channel.recv_exit_status()
        logger.info("$ %s  (rc=%s)\n%s", command, rc, out)
        if str(expected_rc).lower() != "any" and rc != int(expected_rc):
            raise AssertionError(
                "Command %r exited with %s, expected %s. stderr: %s"
                % (command, rc, expected_rc, err.strip())
            )
        return out

    def close_node_connection(self):
        """Close the SSH connection; safe to call when never connected."""
        if self._client is not None:
            self._client.close()
            self._client = None
