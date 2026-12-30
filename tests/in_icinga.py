"""examples/icinga2.conf in a real Icinga 2: a service and a host get their answers."""
import pathlib
import subprocess
import tempfile

from stand_in import JOINED, goals, run, seen, until

run("docker", "build", "-q", "-t", "icinga-with-python", "-f", "tests/icinga.Dockerfile", "tests")
run("docker", "run", "-d", "--name", "icinga", "-h", "icinga-master", "-e", "ICINGA_MASTER=1", "-e", "AUTOMATIO_BASE_URL=http://host.docker.internal:9900",
    "-e", "AUTOMATIO_LOOK_SECONDS=1", "--add-host", "host.docker.internal:host-gateway", "icinga-with-python")


def logs():
    done = subprocess.run(["docker", "logs", "--tail", "400", "icinga"], capture_output=True, text=True, check=False)
    lines = [line for line in (done.stdout + done.stderr).splitlines() if "/v1/objects/" not in line and "HTTP client" not in line and "New client" not in line]
    return "\n".join(lines) + "\nafter the start: " + inside("cat /tmp/notify.log || true")


def inside(command, text=None):
    return run("docker", "exec", "-i", "icinga", "sh", "-c", command, text=text)


until("Icinga runs", lambda: subprocess.run(["docker", "exec", "icinga", "test", "-s", "/var/lib/icinga2/certs/ca.crt", "-a", "-e", "/etc/icinga2/icinga2.conf"], check=False).returncode == 0, logs)
objects = """
object CheckCommand "test-file" {
  command = [ "/bin/sh", "-c", "if [ -e /tmp/$file$ ]; then echo '97% used, \\"/var\\"'; exit 2; fi; echo '41% used'" ]
}
object ApiUser "test" { password = "test-pass-1", permissions = [ "*" ] }
object Host "web-1" { check_command = "test-file", vars.file = "nothing", check_interval = 2s }
object Host "db-1" { check_command = "test-file", vars.file = "down", check_interval = 2s, max_check_attempts = 1, vars.automatio = true }
object Service "Disk /var" {
  host_name = "web-1", check_command = "test-file", vars.file = "full", check_interval = 2s, max_check_attempts = 1
  vars.automatio = true, vars.notification_task = "Tell me why this disk is full."
}
"""
inside("mkdir -p /etc/icinga2/scripts && umask 077 && printf test-key > /etc/icinga2/automatio.key && printf change-me > /etc/icinga2/automatio-api.password")
inside("cat > /etc/icinga2/scripts/notify_automatio.py && chmod 755 /etc/icinga2/scripts/notify_automatio.py", pathlib.Path("notify_automatio.py").read_text())
inside("cat > /etc/icinga2/automatio.conf", pathlib.Path("examples/icinga2.conf").read_text().replace('"--type" =', '"--log-file" = "/tmp/notify.log"\n    "--type" =') + objects)
inside("""grep -q automatio.conf /etc/icinga2/icinga2.conf || echo 'include "automatio.conf"' >> /etc/icinga2/icinga2.conf""")
print(inside("icinga2 daemon -C 2>&1 | tail -n 25"))
run("docker", "restart", "icinga")


def query(kind):
    done = subprocess.run(["docker", "exec", "icinga", "python3", "-c", f"""
import base64, ssl, urllib.request
request = urllib.request.Request("https://localhost:5665/v1/objects/{kind}", headers={{"Authorization": "Basic " + base64.b64encode(b"test:test-pass-1").decode()}})
print(urllib.request.urlopen(request, context=ssl._create_unverified_context(), timeout=10).read().decode())"""], capture_output=True, text=True, check=False)
    import json
    return [row["attrs"] for row in json.loads(done.stdout)["results"]] if done.returncode == 0 else []


until("both hosts are fine", lambda: len([1 for host in query("hosts") if host["name"] in ("web-1", "db-1") and host["state"] == 0 and host["last_check"] > 0]) == 2, logs)
inside("touch /tmp/full /tmp/down")
until("both answers are comments", lambda: {("web-1", "Disk /var"), ("db-1", "")} <= {(c["host_name"], c["service_name"]) for c in query("comments") if c["author"] == "Automatio"}, logs)
for row in query("comments"):
    print(row["host_name"], row["service_name"], row["author"], row["text"])
    assert JOINED in row["text"]
print(goals())
service, host = sorted(goals(), key=lambda goal: "Host problem" in goal)
assert service.startswith("Tell me why this disk is full.") and "Service: Disk /var\nState: CRITICAL" in service and 'Output: 97% used, "/var"' in service
assert host.startswith("Our monitoring reports") and "Host: db-1\nState: DOWN" in host and "Service:" not in host
assert {call[3] for call in seen} == {"Bearer test-key"}
print("all steps passed")
