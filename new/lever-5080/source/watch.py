"""Independent timing heartbeat and Windows transition log for a measured run."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import time


def now():
    return [time.time_ns(), time.perf_counter_ns()]


def beats(path):
    with path.open(newline='') as stream:
        return [list(map(int,r)) for r in csv.reader(stream)]


def segment(beats, start, end, events):
    before=[i for i,b in enumerate(beats) if b[1]<=start[1]]
    after=[i for i,b in enumerate(beats) if b[1]>=end[1]]
    if not before or not after:
        return ['missing_heartbeat'], None
    rows=beats[before[-1]:after[0]+1]
    gaps=[max(abs(b[0]-a[0]),b[1]-a[1])/1e9 for a,b in zip(rows,rows[1:])]
    reasons=[]
    if max(gaps,default=0)>5:reasons.append('heartbeat_gap')
    if abs((end[0]-start[0])-(end[1]-start[1]))>1e9:reasons.append('clocks_disagree')
    if any(start[0]<=r['utc_ns']<=end[0] for r in events if r['transition']):
        reasons.append('system_transition')
    return reasons, max(gaps,default=0)


def power_log(start_ns):
    if sys.platform!='win32':
        return {'available':False,'events':[]}
    # Query the System channel after each timing pass. Timeout never affects a service timer.
    ps = """$start=[DateTimeOffset]::FromUnixTimeSeconds(%s).UtcDateTime.ToLocalTime()
$events=Get-WinEvent -FilterHashtable @{LogName='System';StartTime=$start;Id=1,42,107,506,507} -ErrorAction SilentlyContinue
[void](Get-WinEvent -ListLog System -ErrorAction Stop)
$rows=@($events | Where-Object {($_.ProviderName -eq 'Microsoft-Windows-Kernel-Power' -and $_.Id -in @(42,107,506,507)) -or ($_.ProviderName -in @('Microsoft-Windows-Power-Troubleshooter','Microsoft-Windows-Kernel-General') -and $_.Id -eq 1)} | ForEach-Object {@{provider=$_.ProviderName;id=$_.Id;ticks=$_.TimeCreated.ToUniversalTime().Ticks}})
ConvertTo-Json -InputObject $rows -Compress""" % (start_ns//10**9-1)
    try:
        p=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',ps],capture_output=True,timeout=20,check=True)
        events=json.loads(p.stdout.decode('utf-8-sig'))
        return {'available':True,'events':[{'provider':r['provider'],'id':r['id'],'utc_ns':(r['ticks']-621355968000000000)*100,
                                            'transition':r['provider']!='Microsoft-Windows-Kernel-General'} for r in events]}
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return {'available':False,'error_type':type(e).__name__,'events':[]}


if __name__=='__main__':
    path=Path(sys.argv[1])
    stop=Path(sys.argv[2])
    with path.open('x',newline='',buffering=1) as f:
        out=csv.writer(f)
        while not stop.exists():
            out.writerow(now())
            time.sleep(.5)
        out.writerow(now())
