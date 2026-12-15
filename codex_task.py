"""Run one user-selected job in the user's own official ChatGPT-authenticated CLI."""
import os,subprocess,sys,shutil,json
from pathlib import Path
from director import jobdir,read
here=Path(__file__).resolve().parent

def main(key):
    status=read(jobdir(key)/'status.json')
    if status['phase']!='new':raise SystemExit('请选择尚未运行的新任务。')
    cmd=shutil.which('codex.exe') or shutil.which('codex')
    if not cmd:raise SystemExit('请先安装并登录 Codex CLI。')
    env={k:v for k,v in os.environ.items() if k.upper() not in ('OPENAI_API_KEY','CODEX_API_KEY','OPENAI_BASE_URL')}
    login=subprocess.run([cmd,'login','status'],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    if login.returncode or b'chatgpt' not in login.stdout.lower():raise SystemExit('请用 ChatGPT 登录官方 Codex CLI。')
    opts='mcp_servers.dancebench={command='+json.dumps(Path(sys.executable).as_posix(),ensure_ascii=False)+',args=["-B",'+json.dumps((here/'bridge.py').as_posix(),ensure_ascii=False)+',"'+key+'"],tool_timeout_sec=150,enabled_tools=["dance_status","dance_preview","dance_prepare","dance_repair","dance_finish"],default_tools_approval_mode="approve",required=true}'
    duration=f"{status['seconds']:g} 秒" if status['seconds'] else '全段'
    prompt=f'用 $dancebench 检查任务 {key} 的舞蹈动作，自动修正穿模、平衡表情并让双眼直视镜头，复查全身与面部特写后渲染出 {duration} MMD 成片。'
    print(prompt,flush=True)
    result=subprocess.run([cmd,'exec','--ignore-user-config','--ephemeral','--sandbox','read-only','-C',str(here),
                           '-c',opts,'-c','forced_login_method="chatgpt"',prompt],env=env,stdin=subprocess.DEVNULL)
    if result.returncode or read(jobdir(key)/'status.json')['phase']!='finish':
        raise SystemExit('任务没有完成，请检查工作台的任务状态和日志。')
if __name__=='__main__':main(sys.argv[1])
