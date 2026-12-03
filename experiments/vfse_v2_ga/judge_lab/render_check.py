"""Optional real Edge headless render; isolated profile stays within lab."""
import subprocess,json,shutil
from build_pool import HERE,dump
profile=HERE/'.edge-test-profile'
assert profile.resolve().parent==HERE
edge=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
results=[]
try:
    for width in (1100,360):
        cmd=[edge,'--headless','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-extensions','--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND',f'--user-data-dir={profile}',f'--window-size={width},1100',f'--screenshot={HERE / ("render_"+str(width)+".png")}', '--timeout=10000',(HERE/'poetry_blind_test.html').as_uri()]
        try:
            proc=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=25)
            results.append({'width':width,'exit':proc.returncode,'screenshot_exists':(HERE/f'render_{width}.png').exists(),'stderr':proc.stderr.decode('utf-8',errors='replace')[-1000:]})
        except Exception as e: results.append({'width':width,'error':str(e)})
finally:
    # Delete only the checked, explicitly named disposable profile directory.
    if profile.exists():
        try: shutil.rmtree(profile)
        except OSError as e: results.append({'cleanup_error':str(e)})
    dump('render_check_result.json',results)
print(json.dumps(results,ensure_ascii=False))
