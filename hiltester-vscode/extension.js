'use strict';
const vscode = require('vscode');
const fs = require('fs');
const path = require('path');
const cp = require('child_process');
const crypto = require('crypto');
const SECRETS = ['githubToken','tailscaleAuthKey','wifiPassword'];
const ACTIONS = [['fullProvision','FULL PROVISION'],['burnUsb','Burn USB Only'],['provisionOnly','Provision Only (Already Flashed)'],['deployTest','DEPLOY-TEST'],['cleanGithub','Clean GitHub Branch'],['deprovision','Deprovision HILTester'],['cleanPc','Total Deprovision'],['shutdown','Shut Down Pi'],['diagnostics','Diagnostics'],['runTest','Run Test (Future)']];
const DEFAULT = {displayName:'',githubRepo:'',branch:'',wifiSsid:'',wifiCountry:'US',piHostname:'raspberrypi',piUsername:'hiltester',githubPopulated:false,runActions:false,workflow:'main.yml',notes:''};
let panel,sidebar,activeId=null,running=null,extensionContext=null;
function storage(ctx){return path.join(ctx.globalStorageUri.fsPath,'projects');}
function dir(ctx,id){return path.join(storage(ctx),id);}
function validId(id){return typeof id==='string'&&/^[a-f0-9-]{36}$/.test(id);}
async function read(f){return JSON.parse(await fs.promises.readFile(f,'utf8'));}
async function write(f,v){await fs.promises.mkdir(path.dirname(f),{recursive:true});const tmp=f+'.tmp-'+process.pid;await fs.promises.writeFile(tmp,JSON.stringify(v,null,2)+'\n',{mode:0o600});await fs.promises.rename(tmp,f);}
function isRelease(root){return !!root && fs.existsSync(path.join(root,'launch.py')) && fs.existsSync(path.join(root,'release.json')) && fs.existsSync(path.join(root,'interface','backend','run_all.py'));}
function backendRoot(){
  const pinned=extensionContext?.globalState.get('hiltester.releaseRoot','');
  if(isRelease(pinned))return pinned;
  const configured=vscode.workspace.getConfiguration('hiltester').get('backendRoot','').trim();
  if(isRelease(configured))return configured;
  for(const folder of vscode.workspace.workspaceFolders||[]){
    if(isRelease(folder.uri.fsPath))return folder.uri.fsPath;
    // A VS Code workspace can also contain one or more extracted releases.
    try{for(const entry of fs.readdirSync(folder.uri.fsPath,{withFileTypes:true})){
      if(entry.isDirectory()&&isRelease(path.join(folder.uri.fsPath,entry.name)))return path.join(folder.uri.fsPath,entry.name);
    }}catch{}
  }
  return '';
}
async function selectRelease(ctx){
  const selected=await vscode.window.showOpenDialog({canSelectFolders:true,canSelectFiles:false,canSelectMany:false,openLabel:'Use this HILTester Release',title:'Select extracted release folder (contains launch.py and release.json)'});
  if(!selected?.length)return false;
  const root=selected[0].fsPath;
  if(!isRelease(root))throw Error('Not a valid extracted release. Choose a folder containing launch.py, release.json and interface/backend/run_all.py.');
  await ctx.globalState.update('hiltester.releaseRoot',root);
  await refresh(ctx);notify('Selected release: '+root);return true;
}
async function ensureRelease(ctx){let root=backendRoot();if(!root){const ok=await selectRelease(ctx);if(!ok)return null;root=backendRoot();}return root;}
function python(){return vscode.workspace.getConfiguration('hiltester').get('python','python');}
function manifestError(m){if(!m||m.schema_version!==1||!Array.isArray(m.usb_hardware)||!m.controller||!m.boot_storage)return 'Expected backend schema_version: 1, controller, boot_storage and usb_hardware.';const seen=new Set();for(const x of m.usb_hardware){if(!x||typeof x.id!=='string'||seen.has(x.id)||!/^[0-9a-f]{4}$/i.test(x.usb_vid||'')||!Array.isArray(x.usb_pids)||x.usb_pids.some(p=>!/^[0-9a-f]{4}$/i.test(p)))return 'USB hardware requires unique IDs and four-digit hex USB VID/PIDs.';seen.add(x.id);}return null;}
function backendProject(p){const s=(p.backendProject||p.answers.displayName||'').replace(/[^A-Za-z0-9_.-]/g,'-').replace(/^\.+|\.+$/g,'');if(!s)throw Error('Invalid project name');return s;}
async function projects(ctx){await fs.promises.mkdir(storage(ctx),{recursive:true});const out=[];for(const e of await fs.promises.readdir(storage(ctx),{withFileTypes:true})){if(!e.isDirectory()||!validId(e.name))continue;try{const p=await read(path.join(dir(ctx,e.name),'project.json'));out.push({id:e.name,name:p.answers?.displayName||e.name,provisioned:!!p.provisioned});}catch{}}return out.sort((a,b)=>a.name.localeCompare(b.name));}
async function detail(ctx,id){if(!validId(id))throw Error('Invalid project');const p=await read(path.join(dir(ctx,id),'project.json'));p.answers={...DEFAULT,...p.answers};let m=null;try{m=await read(path.join(dir(ctx,id),'hardware.manifest.json'));}catch{}return {project:p,manifest:m,manifestError:manifestError(m)||null};}
async function refresh(ctx){const list=await projects(ctx);if(activeId&&!list.some(x=>x.id===activeId))activeId=null;const state={type:'state',projects:list,activeId,detail:activeId?await detail(ctx,activeId):null,backendRoot:backendRoot(),releaseVersion:releaseVersion(),extensionVersion:ctx.extension?.packageJSON?.version||JSON.parse(fs.readFileSync(path.join(ctx.extensionPath,'package.json'),'utf8')).version,actions:ACTIONS,running:running?.action||null};panel?.webview.postMessage(state);sidebar?.webview.postMessage(state);}
function releaseVersion(){const root=backendRoot();if(!root)return '';try{return JSON.parse(fs.readFileSync(path.join(root,'release.json'),'utf8')).version||'unknown';}catch{return 'unknown';}}
function post(m){panel?.webview.postMessage(m);sidebar?.webview.postMessage(m);}
function notify(s){post({type:'notice',text:s});}
function log(s){post({type:'log',text:String(s)});}
function webHtml(webview,ctx){const nonce=crypto.randomBytes(16).toString('base64');const css=webview.asWebviewUri(vscode.Uri.file(path.join(ctx.extensionPath,'media','style.css')));const js=webview.asWebviewUri(vscode.Uri.file(path.join(ctx.extensionPath,'media','app.js')));const version=ctx.extension?.packageJSON?.version||JSON.parse(fs.readFileSync(path.join(ctx.extensionPath,'package.json'),'utf8')).version;return `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src ${webview.cspSource}; script-src 'nonce-${nonce}';"><link rel="stylesheet" href="${css}"></head><body><div id="app"></div><script nonce="${nonce}">window.HILTESTER_EXTENSION_VERSION=${JSON.stringify(version)};</script><script nonce="${nonce}" src="${js}"></script></body></html>`;}
function attach(w,ctx){w.options={enableScripts:true,localResourceRoots:[vscode.Uri.file(path.join(ctx.extensionPath,'media'))]};w.html=webHtml(w,ctx);w.onDidReceiveMessage(m=>handle(ctx,m).catch(e=>{notify('Error: '+e.message);vscode.window.showErrorMessage('HILTester: '+e.message);}));}
function open(ctx){if(panel){panel.reveal();refresh(ctx);return;}panel=vscode.window.createWebviewPanel('hiltester.dashboard','HILTester',vscode.ViewColumn.One,{enableScripts:true,retainContextWhenHidden:true,localResourceRoots:[vscode.Uri.file(path.join(ctx.extensionPath,'media'))]});attach(panel.webview,ctx);panel.onDidDispose(()=>panel=null);refresh(ctx);}
class Provider{constructor(ctx){this.ctx=ctx;}resolveWebviewView(view){sidebar=view;attach(view.webview,this.ctx);view.onDidDispose(()=>sidebar=null);refresh(this.ctx);}}
async function confirmPhrase(title,expected,description){const got=await vscode.window.showInputBox({title,prompt:description+' — type '+expected+' to proceed',ignoreFocusOut:true,placeHolder:expected});return got===expected;}
async function envFor(ctx,id){return {...process.env,GITHUB_TOKEN:await ctx.secrets.get(`hiltester.${id}.githubToken`)||'',TAILSCALE_AUTHKEY:await ctx.secrets.get(`hiltester.${id}.tailscaleAuthKey`)||'',HILTESTER_WIFI_PASSWORD:await ctx.secrets.get(`hiltester.${id}.wifiPassword`)||''};}
function cliArgs(info){
  const a=info.project.answers;
  const args=['--project',backendProject(info.project)];
  for(const [key,flag] of [['githubRepo','--repo'],['branch','--branch'],['piHostname','--hostname'],['piUsername','--username'],['wifiSsid','--wifi-ssid'],['wifiCountry','--wifi-country']]){
    if(a[key])args.push(flag,a[key]);
  }
  return args;
}
async function startTask(ctx,id,name,script,args,env,root){
  if(running)throw Error('A HILTester task is already active. Stop or finish it first.');
  const executable=python();
  const task=new vscode.Task({type:'hiltester'},vscode.TaskScope.Global,'HILTester: '+name,'HILTester',new vscode.ProcessExecution(executable,[script,...args],{cwd:root,env:{GITHUB_TOKEN:env.GITHUB_TOKEN,TAILSCALE_AUTHKEY:env.TAILSCALE_AUTHKEY,HILTESTER_WIFI_PASSWORD:env.HILTESTER_WIFI_PASSWORD}}));
  task.presentationOptions={reveal:vscode.TaskRevealKind.Always,focus:true,panel:vscode.TaskPanelKind.New,clear:true,showReuseMessage:false};
  running={action:name,execution:null,id};
  try{
    const execution=await vscode.tasks.executeTask(task);
    running.execution=execution;
    await refresh(ctx);
    notify('Running in the VS Code Task Terminal. Answer the backend prompts there, including ERASE and the physical Pi handoff.');
  }catch(e){running=null;await refresh(ctx);throw e;}
}
async function run(ctx,id,action){
  if(!ACTIONS.some(x=>x[0]===action))throw Error('Unknown action');
  if(action==='runTest'){notify('The dedicated USART/sigrok test is not connected yet.');return;}
  if(running)throw Error('Another HILTester task is running.');
  const root=await ensureRelease(ctx);if(!root)return;
  const info=await detail(ctx,id),a=info.project.answers;
  if(info.manifestError)throw Error('Save the valid hardware manifest before running: '+info.manifestError);
  if(!a.githubRepo && !['burnUsb','diagnostics'].includes(action))throw Error('Save GitHub owner/repo in Configuration.');
  const env=await envFor(ctx,id);
  const project=backendProject(info.project);
  const manifest=path.join(dir(ctx,id),'hardware.manifest.json');
  const names={fullProvision:'FULL PROVISION',burnUsb:'BURN USB',provisionOnly:'PROVISION ONLY',deployTest:'DEPLOY-TEST',cleanGithub:'CLEAN GITHUB',deprovision:'DEPROVISION',cleanPc:'TOTAL DEPROVISION',diagnostics:'DIAGNOSTICS'};
  if(action==='shutdown'){
    await shutdown(ctx,id,info,env);return;
  }
  if(action==='diagnostics'){
    const args=['--project',project];
    await startTask(ctx,id,names[action],path.join(root,'interface','backend','status_backend.py'),args,env,root);return;
  }
  if(['cleanGithub','deprovision','cleanPc'].includes(action)){
    const flags=action==='cleanGithub'?['--github-clean']:action==='deprovision'?['--pi-all','--reset-progress']:['--total-deprovision'];
    const expected=action==='cleanGithub'?'WIPE '+a.githubRepo:action==='deprovision'?'CLEAN '+project:'DEPROVISION '+project;
    const message=action==='cleanGithub'?'This creates a commit deleting tracked GitHub branch files (history remains).':action==='deprovision'?'This removes the HILTester runner/container/checkout but retains OS, Docker, Tailscale and SSH.':'This removes Docker, Tailscale, and HILTester SSH access. It does NOT erase the boot OS.';
    if(!await confirmPhrase('Authorize '+names[action],expected,message+' The backend will request the same phrase again in its terminal.'))return;
    await startTask(ctx,id,names[action],path.join(root,'interface','backend','clean.py'),['--project',project,'--repo',a.githubRepo,...(a.branch?['--branch',a.branch]:[]),...flags],env,root);return;
  }
  // Each provision button invokes launch.py exactly once, so the release controls
  // the runner archive, Github, boot, network, hardware and test lifecycle.
  const fresh=action==='fullProvision'||action==='burnUsb';
  let mode=action==='burnUsb'?'usb':action==='deployTest'||a.runActions?'deploy-test':'deploy';
  let existing=action==='provisionOnly';
  if(action==='deployTest'){
    const choice=await vscode.window.showQuickPick([
      {label:'Fresh Pi / flash USB first',description:'Answer No to the backend existing-Pi prompt; USB will be erased.',value:false},
      {label:'Existing provisioned Pi / skip USB',description:'OS, Tailscale and SSH already working.',value:true}
    ],{title:'DEPLOY-TEST: Which Pi state?',ignoreFocusOut:true});
    if(!choice)return;
    existing=choice.value;
  }
  if(fresh)existing=false;
  const willFlash=action==='burnUsb'||!existing;
  if(willFlash){
    if(!env.TAILSCALE_AUTHKEY && action!=='burnUsb')throw Error('Save the Tailscale auth key under Credentials for fresh provisioning.');
    if(a.wifiSsid&&!env.HILTESTER_WIFI_PASSWORD)throw Error('Save Wi-Fi password under Credentials before flashing.');
    const proceed=await vscode.window.showWarningMessage('FRESH PI: the backend will list USB drives and ask you to type ERASE before overwriting the selected drive. NEVER select your PC system drive. After flashing, you must move the USB to the Pi, attach hardware, power on and press Enter in the task terminal.',{modal:true},'Continue to Drive Selection');
    if(proceed!=='Continue to Drive Selection')return;
  }
  if(mode==='deploy-test'){
    const result=await vscode.window.showWarningMessage(`Authorize GitHub Actions ${a.workflow||'main.yml'} for ${a.githubRepo}? It may flash the connected MCUs and the backend may rerun a failed attempt once.`,{modal:true},'Authorize Test');
    if(result!=='Authorize Test')return;
  }
  if(!a.githubPopulated && mode!=='usb'){
    const result=await vscode.window.showWarningMessage(`The backend may upload starter.tar.gz into ${a.githubRepo}. Confirm this repository is the correct target.`,{modal:true},'Continue');
    if(result!=='Continue')return;
  }
  const args=[mode,...cliArgs(info)];
  // NO --existing-pi for a fresh run. The backend explicitly asks, and the user
  // must answer No in the real terminal. For existing Pi, this flag skips flash.
  if(existing)args.push('--existing-pi');
  if(a.githubPopulated&&mode!=='usb')args.push('--skip-github-init');
  if(mode!=='usb')args.push('--no-clone');
  if(mode==='deploy'||mode==='deploy-test')args.push('--hardware-manifest',manifest);
  if(mode==='deploy-test'&&a.workflow)args.push('--workflow',a.workflow);
  // No --assume-yes: preserve all backend approvals and real ERASE prompt.
  if(willFlash&&mode!=='usb'){
    await vscode.window.showInformationMessage('When the task asks "Pi already has an OS, Tailscale and SSH?", answer NO. After flashing, move the Samsung USB to the Pi, connect ST-LINK/Pico, power on, then press ENTER in the terminal.',{modal:true},'Open Task Terminal');
  }
  await startTask(ctx,id,names[action],path.join(root,'launch.py'),args,env,root);
}
async function shutdown(ctx,id,info,env){const p=backendProject(info.project);const file=path.join(require('os').homedir(),'.hiltester','projects',p,'network_state.json');const net=await read(file);if(!net.tailscale_ip||!net.ssh_user)throw Error('Pi network state is missing. Run provisioning/network diagnostics first.');const yes=await confirmPhrase('Shutdown Raspberry Pi','SHUTDOWN',`Send shutdown to ${net.ssh_user}@${net.tailscale_ip}?`);if(!yes)return;const key=path.join(require('os').homedir(),'.hiltester','projects',p,'ssh','id_ed25519');const args=['-o','BatchMode=yes','-o','ConnectTimeout=10','-i',key,`${net.ssh_user}@${net.tailscale_ip}`,'sudo shutdown -h now'];const child=cp.spawn('ssh',args,{shell:false,windowsHide:true,stdio:'ignore'});await new Promise((res,rej)=>{child.on('error',rej);child.on('close',code=>code===0?res():rej(Error('SSH shutdown failed: '+code)));});notify('Shutdown command sent. The Pi will disconnect.');}
async function handle(ctx,m){if(!m||typeof m.type!=='string')return;if(m.type==='ready'){await refresh(ctx);return;}if(m.type==='selectRelease'){await selectRelease(ctx);return;}if(m.type==='openDashboard'){open(ctx);return;}if(m.type==='openUrl'){const url=new URL(String(m.url));if(url.protocol==='https:'&&['github.com','login.tailscale.com','tailscale.com'].includes(url.hostname))await vscode.env.openExternal(vscode.Uri.parse(url.toString()));return;}if(m.type==='select'){if(m.id!==null&&!validId(m.id))throw Error('Invalid project');activeId=m.id;await refresh(ctx);return;}
  if(m.type==='create'){
    const name=await vscode.window.showInputBox({title:'New HILTester project',prompt:'Project name (used for backend state and SSH key identity)',ignoreFocusOut:true,validateInput:x=>!/^[A-Za-z0-9_.-]{1,80}$/.test(x)?'Use letters, digits, dots, dashes or underscores (max 80).':null});if(!name)return;const id=crypto.randomUUID();const p={schemaVersion:2,id,backendProject:name,answers:{...DEFAULT,displayName:name},provisioned:false};await write(path.join(dir(ctx,id),'project.json'),p);const source=path.join(backendRoot()||'', 'interface','backend','hardware_manifest.json');if(backendRoot()&&fs.existsSync(source)){const m=await read(source);if(!manifestError(m))await write(path.join(dir(ctx,id),'hardware.manifest.json'),m);}activeId=id;await refresh(ctx);return;
  }
  if(!validId(m.id))throw Error('Select a project');const d=dir(ctx,m.id);if(m.type==='delete'){const p=await detail(ctx,m.id);if(await vscode.window.showWarningMessage(`Delete ${p.project.answers.displayName} local VS Code project? Pi and GitHub will NOT be cleaned.`,{modal:true},'Delete')!=='Delete')return;await fs.promises.rm(d,{recursive:true,force:true});for(const key of SECRETS)await ctx.secrets.delete(`hiltester.${m.id}.${key}`);activeId=null;await refresh(ctx);return;}
  if(m.type==='saveAnswers'){const info=await detail(ctx,m.id);const obj={...DEFAULT};for(const k of Object.keys(DEFAULT)){if(['runActions','githubPopulated'].includes(k))obj[k]=!!m.answers?.[k];else obj[k]=String(m.answers?.[k]??'').slice(0,2048);}if(!/^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(obj.githubRepo))throw Error('GitHub repo must be owner/repository');if(!obj.piHostname||!obj.piUsername)throw Error('Pi hostname and Linux username are needed to create a new OS.');info.project.answers=obj;await write(path.join(d,'project.json'),info.project);await refresh(ctx);notify('Configuration saved.');return;}
  if(m.type==='saveSecrets'){for(const k of SECRETS)if(typeof m.values?.[k]==='string'&&m.values[k])await ctx.secrets.store(`hiltester.${m.id}.${k}`,m.values[k]);notify('Credentials saved in VS Code SecretStorage.');return;}
  if(m.type==='saveManifest'){let mm;try{mm=JSON.parse(m.json);}catch(e){throw Error('Invalid JSON: '+e.message);}const e=manifestError(mm);if(e)throw Error(e);await write(path.join(d,'hardware.manifest.json'),mm);await refresh(ctx);notify('Backend-compatible manifest saved.');return;}
  if(m.type==='loadManifest'){const root=await ensureRelease(ctx);if(!root)return;const source=path.join(root,'interface','backend','hardware_manifest.json');const mm=await read(source);const e=manifestError(mm);if(e)throw Error(e);await write(path.join(d,'hardware.manifest.json'),mm);await refresh(ctx);notify('Loaded backend hardware_manifest.json.');return;}
  if(m.type==='openFolder'){await vscode.env.openExternal(vscode.Uri.file(d));return;}if(m.type==='run'){await run(ctx,m.id,m.action);return;}if(m.type==='stop'){if(running?.execution)await vscode.tasks.terminateTask(running.execution);notify('Requested task termination. Already-started remote/GitHub actions may continue.');}
}
function activate(ctx){extensionContext=ctx;ctx.subscriptions.push(vscode.tasks.onDidEndTaskProcess(e=>{if(running?.execution===e.execution){const name=running.action;running=null;notify(`Task ${name} exited with code ${e.exitCode}. Check the task terminal and backend state for result.`);refresh(ctx).catch(()=>{});}}),vscode.commands.registerCommand('hiltester.open',()=>open(ctx)),vscode.window.registerWebviewViewProvider('hiltester.launcher',new Provider(ctx)));}
function deactivate(){}
module.exports={activate,deactivate};
