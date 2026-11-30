"""Make a narrated local rehearsal from actual browser frames. Windows + Edge."""
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import wave
from playwright.sync_api import sync_playwright
from imageio_ffmpeg import get_ffmpeg_exe

ROOT=Path(__file__).resolve().parents[1]
LINES=[
"Two tolls, four minutes apart. One vehicle. If you manage a fleet, which charge would you take to your FASTag issuer? This is Ghost Toll, running a sample trip on the Mumbai Pune Expressway.",
"Khalapur and Talegaon are thirty nine kilometres apart in a straight line. The system opens a case. At this point, the two toll records alone cannot tell us which crossing to question.",
"Now the tracker reconnects. Its fix was captured ten seconds after the Khalapur crossing. Ghost Toll receives it later, checks the vehicle and the fix accuracy, and flags the one hundred and seventy five rupee Talegaon debit for review. The driver has entered nothing.",
"The original uncertainty is still here, beside the revised finding. An operator can download the evidence for the issuer. In a connected fleet, an authorised transaction feed supplies the debits, and the existing tracker supplies the fixes.",
"The AWS deployment package uses a scheduler for exports, queues for incoming records, Lambda for the check, and Dynamo D B for the case history. This local preview shows one charge to investigate. Actual refunds and time saved would be measured in a fleet pilot."
]
def narrate(folder):
    lengths=[]
    for i,line in enumerate(LINES):
        path=folder/f"voice{i}.wav"
        cmd="Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Rate=1; $s.SetOutputToWaveFile($env:GHOST_WAV); $s.Speak($env:GHOST_NARRATION); $s.Dispose()"
        subprocess.run(["powershell.exe","-NoProfile","-Command",cmd],env=dict(os.environ,GHOST_WAV=str(path),GHOST_NARRATION=line),check=True)
        with wave.open(str(path)) as w:lengths.append(w.getnframes()/w.getframerate())
    return lengths

def main():
    ff=get_ffmpeg_exe()
    with tempfile.TemporaryDirectory(dir=ROOT/".local") as tmp,sync_playwright() as p:
        folder=Path(tmp);lengths=narrate(folder)
        browser=p.chromium.launch(channel="msedge",headless=True)
        page=browser.new_page(viewport={"width":1400,"height":960},device_scale_factor=1)
        page.goto("http://127.0.0.1:8765/")
        page.locator("#finding",has_text="Dispute").wait_for(timeout=35000)
        page.screenshot(path=folder/"0.png")
        page.get_by_role("button",name="Run sample trip").click()
        page.locator("#finding",has_text="GPS needed before choosing a charge").wait_for(timeout=7000)
        page.screenshot(path=folder/"1.png")
        page.locator("#finding",has_text="Dispute").wait_for(timeout=30000)
        page.screenshot(path=folder/"2.png")
        page.locator(".ledger").scroll_into_view_if_needed()
        with page.expect_download() as dl:page.locator("#download").click()
        dl.value.save_as(folder/"case.json")
        packet=json.loads((folder/"case.json").read_text())
        assert len(packet["history"])==2 and packet["decision"]["flagged"]=="FT-7042"
        page.screenshot(path=folder/"3.png")
        page.locator("summary").click();page.locator("footer").scroll_into_view_if_needed()
        page.screenshot(path=folder/"4.png")
        page.set_viewport_size({"width":390,"height":844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        browser.close()
        for i,seconds in enumerate(lengths):
            subprocess.run([ff,"-y","-loglevel","error","-loop","1","-framerate","12","-i",str(folder/f"{i}.png"),"-i",str(folder/f"voice{i}.wav"),"-t",str(seconds),"-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p","-c:a","aac","-ar","44100","-ac","2",str(folder/f"{i}.mp4")],check=True)
        listing=folder/"parts.txt";listing.write_text("".join(f"file '{i}.mp4'\n" for i in range(len(lengths))))
        out=ROOT/"submission/Ghost_Toll_Local_Preview.mp4"
        subprocess.run([ff,"-y","-loglevel","error","-f","concat","-safe","0","-i",str(listing),"-c","copy","-movflags","+faststart",str(out)],check=True)
        print(out,round(sum(lengths),1),"seconds")

if __name__=="__main__":main()

