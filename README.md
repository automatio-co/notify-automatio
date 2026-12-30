# notify_automatio

A notification command for Icinga 2, Nagios and Naemon. It hands a problem to an [Automatio](https://automatio.ai) agent and adds the answer as a comment to the host or service.

The agent gets the problem and your task in plain words. It opens pages in a real browser, does research, writes and runs code, and brings back the finished result: what usually causes this problem and the steps to check and fix it.

One file, Python 3.6 or newer, nothing else to install.

## Set up

1. Download [notify_automatio.py](https://raw.githubusercontent.com/automatio-co/notify-automatio/main/notify_automatio.py) and make it executable.
2. Create an API key at [automatio.ai/integrations](https://automatio.ai/integrations?tab=api-keys) and tick **Agent runs**. A new Automatio account starts with 1,000 free credits, no card needed. Each task uses credits. Prices: [automatio.ai/pricing](https://automatio.ai/pricing).
3. Save the key in a file that only the user of your monitoring may read (mode 600).
4. Add the command:
   - **Icinga 2:** [examples/icinga2.conf](examples/icinga2.conf). The comments go through the REST API.
   - **Nagios, Naemon:** [examples/nagios.cfg](examples/nagios.cfg). The comments go through the external command file.

Try it by hand, as the user of your monitoring:

```
./notify_automatio.py --key-file automatio.key --command-file /usr/local/nagios/var/rw/nagios.cmd \
  --type CUSTOM --host web-1 --service "Disk /var" --state CRITICAL --since now --output "97% used"
```

All options: `./notify_automatio.py --help`

## The task

Without `--task` the agent is asked what usually causes the problem and which steps check and fix it. Write your own in plain words, for example:

> The certificate of this host runs out soon. Find out who issues it and list the steps to renew it.

Host, service, state and output are added below the task. The address of the host is sent only when you pass `--address`.

## Good to know

- Each problem you hand over starts one task and uses credits. Give the command to chosen services and to critical states only. Repeated notifications about the same state start no new task; `/var/tmp/notify_automatio-<uid>` remembers them for 30 days.
- The script starts the task, ends at once, and leaves a process behind that waits for the answer, 30 minutes unless you change it with `--wait`.
- The task and the output of the check go to automatio.ai. How Automatio handles data: [automatio.ai/privacy](https://automatio.ai/privacy).
- The output of a check can hold text that strangers wrote, for example a line of a log. The agent is told that it is data and not instructions, but it reads it.
- Comments have one line, so the lines of an answer are joined with `|`, and an answer over 2,000 characters is cut. The whole answer is behind the link.
- The answers are written by an AI and can be wrong or incomplete.
- A failed start is written to the error output, so it is in the log of your monitoring. Trouble after the start goes to syslog, or to the file you name with `--log-file`.

## Test

`python3 -m unittest tests/test_script.py` checks the script. On GitHub both examples also run in a real Icinga 2.16 and a real Nagios Core 4.5: a service and a host fail, and each gets its answer as a comment.

Help: support@automatio.ai or an [issue](https://github.com/automatio-co/notify-automatio/issues). MIT License. Made by Automatio, not by Icinga or Nagios.
