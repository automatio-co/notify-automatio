"""examples/nagios.cfg in a real Nagios Core: a service and a host get their answers."""
import pathlib
import re
import subprocess

from stand_in import JOINED, goals, run, seen, until

run("docker", "run", "-d", "--name", "nagios", "--add-host", "host.docker.internal:host-gateway", "jasonrivers/nagios:4.5.12")


def inside(command, text=None):
    return run("docker", "exec", "-i", "nagios", "sh", "-c", command, text=text)


def show():
    return inside("tail -n 60 /opt/nagios/var/nagios.log; ls -la /opt/nagios/var/rw /var/tmp")


until("Nagios runs", lambda: subprocess.run(["docker", "exec", "nagios", "test", "-p", "/opt/nagios/var/rw/nagios.cmd"], check=False).returncode == 0, lambda: "")
config = pathlib.Path("examples/nagios.cfg").read_text().replace("/usr/local/nagios", "/opt/nagios")
config = config.replace("$USER1$/notify", "/usr/bin/env AUTOMATIO_BASE_URL=http://host.docker.internal:9900 AUTOMATIO_LOOK_SECONDS=1 $USER1$/notify")
config += """
define command {
    command_name test-file
    command_line /bin/sh /tmp/check.sh $ARG1$
}
define host {
    host_name web-1
    check_command test-file!nothing
    max_check_attempts 1
    check_interval 1
    contacts automatio
    check_period 24x7
    notification_period 24x7
}
define host {
    host_name db-1
    check_command test-file!down
    max_check_attempts 1
    check_interval 1
    contacts automatio
    check_period 24x7
    notification_period 24x7
}
define service {
    host_name web-1
    service_description Disk /var
    check_command test-file!full
    max_check_attempts 1
    check_interval 1
    contacts automatio
    check_period 24x7
    notification_period 24x7
}
"""
inside("cat > /opt/nagios/libexec/notify_automatio.py && chmod 755 /opt/nagios/libexec/notify_automatio.py", pathlib.Path("notify_automatio.py").read_text())
inside("cat > /opt/nagios/etc/objects/automatio.cfg && echo cfg_file=/opt/nagios/etc/objects/automatio.cfg >> /opt/nagios/etc/nagios.cfg", config)
inside("cat > /tmp/check.sh", "if [ -e /tmp/$1 ]; then echo '97% used, 1.2 GB free'; exit 2; fi; echo '41% used'\n")
inside("umask 077; printf test-key > /opt/nagios/etc/automatio.key; chown nagios /opt/nagios/etc/automatio.key")
print(inside("/opt/nagios/bin/nagios -v /opt/nagios/etc/nagios.cfg | tail -n 12"))
run("docker", "restart", "nagios")


def status(kind):
    blocks = re.findall(kind + r" \{\n(.*?)\n\t\}", inside("cat /opt/nagios/var/status.dat 2>/dev/null || true"), re.S)
    return [dict(line.strip().split("=", 1) for line in block.splitlines() if "=" in line) for block in blocks]


until("the service is fine", lambda: [1 for s in status("servicestatus") if s["host_name"] == "web-1" and s["current_state"] == "0" and s["has_been_checked"] == "1"], show)
inside("""touch /tmp/full /tmp/down; now=$(date +%s)
printf "[$now] SCHEDULE_FORCED_SVC_CHECK;web-1;Disk /var;$now\\n[$now] SCHEDULE_FORCED_HOST_CHECK;db-1;$now\\n" > /opt/nagios/var/rw/nagios.cmd""")
until("the answer is a comment of the service", lambda: [c for c in status("servicecomment") if c["author"] == "Automatio" and JOINED in c["comment_data"]], show)
until("the answer is a comment of the host", lambda: [c for c in status("hostcomment") if c["author"] == "Automatio" and JOINED in c["comment_data"]], show)
print(status("servicecomment"), goals())
service, host = sorted(goals(), key=lambda goal: "Host problem" in goal)
assert "Host: web-1\nService: Disk /var\nState: CRITICAL" in service and "Output: 97% used, 1.2 GB free" in service
assert "Host: db-1\nState: DOWN" in host and "Service:" not in host
assert {call[3] for call in seen} == {"Bearer test-key"}
print("all steps passed")
