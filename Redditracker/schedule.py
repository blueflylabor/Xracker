"""Manage the macOS launchd job for background due syncs."""
import argparse
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tracker as t

LABEL = "local.redditracker.sync"
PLIST = Path.home() / "Library" / "LaunchAgents" / (LABEL+".plist")

def launch(*args):
    return subprocess.run(["launchctl",*args],capture_output=True,text=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("command",choices=["install","uninstall","status","due"])
    args=p.parse_args()
    t.init()
    if args.command=="due":
        if t.settings()["enabled"]:
            for row in t.targets():
                if row["active"] and row["next_run"]<=__import__("time").time():
                    t.sync_one(row["key"])
        return
    if sys.platform!="darwin":
        p.error("launchd is available on macOS only")
    domain=f"gui/{os.getuid()}"
    if args.command=="status":
        result=launch("print",domain+"/"+LABEL)
        print("Loaded" if result.returncode==0 else "Not loaded")
        return
    if args.command=="uninstall":
        launch("bootout",domain+"/"+LABEL)
        PLIST.unlink(missing_ok=True)
        t.save_settings({"enabled":False})
        print("Removed")
        return
    PLIST.parent.mkdir(parents=True,exist_ok=True)
    job={"Label":LABEL,"ProgramArguments":[sys.executable,str(t.ROOT/"schedule.py"),"due"],
         "StartInterval":1800,"RunAtLoad":True,
         "StandardOutPath":str(t.DATA/"launchd.log"),"StandardErrorPath":str(t.DATA/"launchd.log")}
    launch("bootout",domain+"/"+LABEL)
    with PLIST.open("wb") as f: plistlib.dump(job,f)
    result=launch("bootstrap",domain,str(PLIST))
    if result.returncode: raise SystemExit(result.stderr)
    t.save_settings({"enabled":True})
    print("Installed",PLIST)

if __name__=="__main__": main()
