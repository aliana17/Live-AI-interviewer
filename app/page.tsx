'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { validateCredentials, readAuthError, credentialTransportError, credentialRequest, type AuthErrors } from './lib/auth-validation';

type Stage = 'setup' | 'outline' | 'interview' | 'review';
type Turn = { question: string; answer: string; feedback: string };
const API = (process.env.NEXT_PUBLIC_API_URL || 'https://localhost:8000').replace(/\/+$/, '');
let csrfToken = '';
async function apiFetch(url: string, init: RequestInit = {}) {
  const headers=new Headers(init.headers); if(csrfToken)headers.set('X-CSRF-Token',csrfToken);
  const response=await fetch(url,{...init,headers,credentials:'include'});
  if(response.status===401&&!url.includes('/auth/'))window.dispatchEvent(new Event('coach-expired'));
  return response;
}

type Saved = { role: string; context: string; resumeText: string; questions: string[]; index: number; turns: Turn[]; stage: Stage; sessionId?: string; activeQuestionId?: number | null };

const starterQuestions = [
  'Walk me through a project you are especially proud of.',
  'Tell me about a time you had to work through an ambiguous problem.',
  'What would you bring to this role in your first 90 days?'
];

export default function Home() {
  const [stage, setStage] = useState<Stage>('setup');
  const [role, setRole] = useState('');
  const [context, setContext] = useState('');
  const [resume, setResume] = useState('');
  const [questions, setQuestions] = useState(starterQuestions);
  const [index, setIndex] = useState(0);
  const [answer, setAnswer] = useState('');
  const [turns, setTurns] = useState<Turn[]>([]);
  const [listening, setListening] = useState(false);
  const [camera, setCamera] = useState(false);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [resumeText, setResumeText] = useState('');
  const [consent,setConsent]=useState(false);
  const [sessionId, setSessionId] = useState('');
  const [activeQuestionId, setActiveQuestionId] = useState<number | null>(null);
  const [token, setToken] = useState('');
  const [history,setHistory]=useState<any[]>([]);
  const [sessionState,setSessionState]=useState('');
  const [requirements,setRequirements]=useState<any[]>([]);
  const [segments,setSegments]=useState<any[]>([]);
  const [questionSkills,setQuestionSkills]=useState<string[]>([]);
  const [targetSkill,setTargetSkill]=useState('');const [patterns,setPatterns]=useState<any>(null);
  const [email, setEmail] = useState(''); const [password, setPassword] = useState('');
  const [authErrors,setAuthErrors]=useState<AuthErrors>({});
  const [authReady,setAuthReady]=useState(false);
  const [evidenceReport,setEvidenceReport]=useState<any>(null);
  const [correctionId,setCorrectionId]=useState<number|null>(null);const [correctionText,setCorrectionText]=useState('');
  const [sources,setSources]=useState<any[]>([]);
  const [speaking, setSpeaking] = useState(false);
  const [cameraStream, setCameraStream] = useState<MediaStream | null>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const mediaEpoch=useRef(0);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const micRef = useRef<MediaStream | null>(null);
  const recordingTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const playbackRef = useRef<HTMLAudioElement | null>(null);
  const audioUrlRef = useRef<string | null>(null);
  const audioRequestRef = useRef<AbortController | null>(null);
  const [transcribing, setTranscribing] = useState(false);
  const [audioLoading, setAudioLoading] = useState(false);

  function stopPlayback() {
    audioRequestRef.current?.abort();
    playbackRef.current?.pause(); playbackRef.current = null;
    if (audioUrlRef.current) URL.revokeObjectURL(audioUrlRef.current);
    audioUrlRef.current = null; setSpeaking(false); setAudioLoading(false);
  }
  useEffect(() => () => {
    mediaEpoch.current++;stopPlayback();
    if (recordingTimer.current) clearTimeout(recordingTimer.current);
    if (recorderRef.current) { recorderRef.current.onstop = null; if (recorderRef.current.state !== 'inactive') recorderRef.current.stop(); }
    micRef.current?.getTracks().forEach(t => t.stop());
  }, [stage, token, activeQuestionId]);
  useEffect(()=>()=>{cameraStream?.getTracks().forEach(t=>t.stop())},[cameraStream,stage,token]);
  useEffect(() => { if (stage === 'interview' && activeQuestionId) void speakQuestion(); }, [stage, activeQuestionId]);

  useEffect(() => {
    setAuthReady(true);localStorage.removeItem('coach-token');localStorage.removeItem('interview-coach-session');
    apiFetch(`${API}/auth/me`).then(r=>r.ok?r.json():null).then(data=>{if(data){csrfToken=data.csrf_token;setToken(data.user.id);void refreshHistory();}}).catch(()=>{});
    const expire=()=>{csrfToken='';setToken('');setActiveQuestionId(null);setListening(false);setTranscribing(false);setCameraStream(null);setEvidenceReport(null);setSegments([]);setRequirements([]);setPatterns(null);setSources([]);setCorrectionId(null);setCorrectionText('');setSessionId('');setTurns([]);setAnswer('');setQuestions(starterQuestions);setResumeText('');setRole('');setContext('');setHistory([]);setStage('setup');setNotice('Session expired. Please sign in again.');};
    window.addEventListener('coach-expired',expire);return()=>window.removeEventListener('coach-expired',expire);
  }, []);
  async function refreshHistory(){const r=await apiFetch(`${API}/sessions`);if(r.ok)setHistory(await r.json());}
  async function restoreSession(id:string){
    const r=await apiFetch(`${API}/sessions/${id}`);const d=await r.json();if(!r.ok)throw new Error(d.detail||'Could not load session');
    setSessionId(id);setRole(d.role);setContext(d.context);setRequirements(d.requirements);setSources(d.sources||[]);setSessionState(d.status);
    const primary=d.questions.filter((q:any)=>q.kind==='primary');
    setQuestionSkills(primary.map((q:any)=>q.requirement_id));
    setTurns(d.questions.flatMap((q:any)=>q.answers.filter((a:any)=>a.state==='evaluated').map((a:any)=>({question:q.text,answer:a.transcript,feedback:a.feedback}))));
    if(d.status==='setup'){setStage('setup');return;}
    if(d.status==='outline_review'){setQuestions(primary.map((q:any)=>q.text));setStage('outline');return;}
    if(d.status==='complete'){setStage('review');return;}
    const active=d.questions.find((q:any)=>q.id===d.current_question_id);setActiveQuestionId(active?.id||null);setTargetSkill(active?.requirement_id||'');
    setQuestions(active?[active.text]:[]);setIndex(0);setStage('interview');
  }
  async function retrySession(){if(!sessionId)return;setBusy(true);try{
    if(sessionState==='evaluation_pending'){const retry=await apiFetch(`${API}/sessions/${sessionId}/retry`,{method:'POST'});if(!retry.ok){const d=await retry.json();throw new Error(d.detail);}}
    const next=await apiFetch(`${API}/sessions/${sessionId}/next`,{method:'POST'});if(!next.ok){const d=await next.json();throw new Error(d.detail);}
    await restoreSession(sessionId);setAnswer('');setNotice('');
  }catch(e){setNotice(e instanceof Error?e.message:'Could not continue');}finally{setBusy(false)}}
  useEffect(()=>{if(stage==='review'&&sessionId) apiFetch(`${API}/sessions/${sessionId}/evidence-report`).then(r=>r.ok?r.json():null).then(setEvidenceReport).catch(()=>setEvidenceReport(null));},[stage,sessionId]);

  const progress = useMemo(() => `${Math.min(index + 1, questions.length)} of ${questions.length}`, [index, questions.length]);
  async function buildOutline() {
    setBusy(true); setNotice('');
    try {
      const create = await apiFetch(`${API}/sessions`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ role, context, resume_text: resumeText,consent }) });
      if (!create.ok) throw new Error('Could not save session. Is the FastAPI backend running?');
      const created = await create.json(); setSessionId(created.id);setSessionState('setup');await refreshHistory();
      const response = await apiFetch(`${API}/sessions/${created.id}/outline`, { method: 'POST' });
      const data = await response.json(); if (!response.ok) throw new Error(typeof data.detail==='string'?data.detail:'Could not build an outline');
      await restoreSession(created.id);await refreshHistory();
    } catch (error) { setNotice(error instanceof Error ? error.message : 'Could not build an outline'); }
    finally { setBusy(false); }
  }
  async function retryOutline() {
    if(!sessionId)return;setBusy(true);setNotice('');
    try{const response=await apiFetch(`${API}/sessions/${sessionId}/outline`,{method:'POST'});const data=await response.json();if(!response.ok)throw new Error(data.detail||'Could not build an outline');await restoreSession(sessionId);await refreshHistory();}
    catch(e){setNotice(e instanceof Error?e.message:'Could not retry outline');}finally{setBusy(false)}
  }
  async function saveAnswer() {
    if (!answer.trim() || listening || transcribing) return;
    setBusy(true); setNotice('');
    let feedback = '';
    try { if (!activeQuestionId) throw new Error('No active question. Resume the session to continue.'); const response = await apiFetch(`${API}/questions/${activeQuestionId}/answers`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ transcript: answer.trim(),segments }) }); const data = await response.json(); if (!response.ok) throw new Error(data.detail || 'Feedback unavailable'); feedback = data.feedback; }
    catch (error) { setNotice(error instanceof Error?error.message:'Could not submit');await restoreSession(sessionId).catch(()=>{});setBusy(false);return;}
    setTurns([...turns, { question: questions[index], answer: answer.trim(), feedback }]);
    setAnswer('');
    setListening(false);
    if (sessionId) { try { const response = await apiFetch(`${API}/sessions/${sessionId}/next`, { method: 'POST' }); if(!response.ok) throw new Error('Next question unavailable'); const next = await response.json(); if (next.complete){setSessionState('complete');setStage('review');} else { setActiveQuestionId(next.question_id);setTargetSkill(next.requirement_id); setQuestions(qs => { const copy=[...qs]; copy[index+1]=next.question; return copy; }); setIndex(i => i + 1); } } catch { setActiveQuestionId(null);setNotice('Answer saved. Press Continue to retry the next question.'); } }
    await refreshHistory();setBusy(false);
  }
  async function toggleSpeech() {
    if (recorderRef.current?.state === 'recording') { recorderRef.current.stop(); return; }
    if (!activeQuestionId || transcribing || listening) return;
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') { setNotice('Microphone recording needs a supported browser on HTTPS or localhost.'); return; }
    stopPlayback(); setNotice(''); setListening(true);const epoch=mediaEpoch.current;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({audio:true});if(epoch!==mediaEpoch.current){stream.getTracks().forEach(t=>t.stop());return;} micRef.current=stream;
      const mime = ['audio/webm;codecs=opus','audio/mp4','audio/ogg;codecs=opus'].find(t=>MediaRecorder.isTypeSupported(t));
      const recorder = mime ? new MediaRecorder(stream,{mimeType:mime}) : new MediaRecorder(stream); recorderRef.current=recorder;
      const chunks: BlobPart[]=[]; const questionId=activeQuestionId; let size=0;
      recorder.ondataavailable = e=>{if(e.data.size){chunks.push(e.data);size+=e.data.size;if(size>14*1024*1024&&recorder.state==='recording')recorder.stop();}};
      recorder.onstop = async()=>{
        if(recordingTimer.current)clearTimeout(recordingTimer.current);
        stream.getTracks().forEach(t=>t.stop()); micRef.current=null; recorderRef.current=null; setListening(false); if(epoch!==mediaEpoch.current)return;setTranscribing(true);
        try {
          const blob=new Blob(chunks,{type:recorder.mimeType}); const form=new FormData(); form.append('file',blob,'answer');
          const response=await apiFetch(`${API}/questions/${questionId}/transcribe`,{method:'POST',body:form}); const data=await response.json();
          if(!response.ok)throw new Error(data.detail||'Transcription failed');
          if(epoch!==mediaEpoch.current)return;setAnswer(data.text);setSegments(data.segments); setNotice('Review and correct your transcript, then submit your answer.');
        } catch(e) {setNotice(e instanceof Error?e.message:'Transcription failed. Please record again.');}
        finally{if(epoch===mediaEpoch.current)setTranscribing(false);}
      };
      recorder.onerror=()=>{setNotice('Microphone recording failed. Please try again.');if(recorder.state!=='inactive')recorder.stop();stream.getTracks().forEach(t=>t.stop());setListening(false);};
      recorder.start(1000); recordingTimer.current=setTimeout(()=>{if(recorder.state==='recording')recorder.stop();},175000);
    }catch{micRef.current?.getTracks().forEach(t=>t.stop());setListening(false);setNotice('Could not access the microphone. Check permission and try again.');}
  }
  async function reset() {  setSessionId(''); setActiveQuestionId(null); setStage('setup'); setTurns([]); setIndex(0); setAnswer(''); setNotice(''); setRole(''); setContext(''); setResume(''); setResumeText(''); setQuestions(starterQuestions); setSessionState('');setConsent(false);setSegments([]);setRequirements([]);setEvidenceReport(null);setListening(false);setTranscribing(false);disableCamera(); }

  async function readResume(file?: File) { if (!file) return; setResume(file.name); setNotice('');setBusy(true); try { const form = new FormData(); form.append('file', file); const response = await apiFetch(`${API}/documents/extract`, { method: 'POST', body: form }); const data = await response.json(); if (!response.ok) throw new Error(data.detail || 'Could not read document'); setResumeText(data.text); } catch (e) { setResume(''); setNotice(e instanceof Error ? e.message : 'Could not read document'); }finally{setBusy(false)} }

  async function speakQuestion() {
    if (!activeQuestionId || listening || transcribing) return;
    stopPlayback(); const controller=new AbortController(); audioRequestRef.current=controller; setAudioLoading(true);
    try {
      const r=await apiFetch(`${API}/questions/${activeQuestionId}/speech`,{method:'POST',signal:controller.signal});
      if(!r.ok)throw new Error('Question audio unavailable. You can retry or read the question.');
      const blob=await r.blob(); if(controller.signal.aborted)return;
      const url=URL.createObjectURL(blob); audioUrlRef.current=url; const audio=new Audio(url); playbackRef.current=audio;
      audio.onended=()=>stopPlayback(); audio.onerror=()=>{stopPlayback();setNotice('Audio playback failed. Please retry.');};
      await audio.play();setSpeaking(true);
    }catch(e){if(!controller.signal.aborted){stopPlayback();setNotice(e instanceof Error&&e.name==='NotAllowedError'?'Press Hear the question to enable audio playback.':e instanceof Error?e.message:'Question audio unavailable.');}}
    finally{if(!controller.signal.aborted)setAudioLoading(false);}
  }
  async function enableCamera() { const epoch=mediaEpoch.current;try { const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });if(epoch!==mediaEpoch.current){stream.getTracks().forEach(t=>t.stop());return;} setCameraStream(stream); if (videoRef.current) videoRef.current.srcObject = stream; } catch { setNotice('Camera permission was not granted. You can continue without camera coaching.'); } }
  function disableCamera() { cameraStream?.getTracks().forEach(t => t.stop()); setCameraStream(null); }

  async function authenticate(mode:'login'|'signup') {
    if(busy)return;
    const transportError=credentialTransportError(API,window.location.href);if(transportError){setNotice(transportError);return;}
    const errors=validateCredentials(email,password);setAuthErrors(errors);setNotice('');
    if(Object.keys(errors).length){document.getElementById(errors.email?'auth-email':'auth-password')?.focus();return;}
    setBusy(true);
    try {
      const r=await apiFetch(`${API}/auth/${mode}`,credentialRequest(email,password));
      const d=await r.json().catch(()=>null);
      if(!r.ok){const error=readAuthError(d);setAuthErrors(error.fields);setNotice(error.message);if(error.fields.email||error.fields.password)document.getElementById(error.fields.email?'auth-email':'auth-password')?.focus();return;}
      csrfToken=d.csrf_token;setToken(d.user.id);setPassword('');setAuthErrors({});setStage('setup');
      await refreshHistory();
    }catch(e){setNotice(e instanceof Error?e.message:'Could not reach the account service. Please retry.');}
    finally{setBusy(false)}
  }
  async function logout(){const r=await apiFetch(`${API}/auth/logout`,{method:'POST'});if(!r.ok){setNotice('Could not sign out. Retry.');return;}csrfToken='';setToken('');setActiveQuestionId(null);setListening(false);setTranscribing(false);setCameraStream(null);setEvidenceReport(null);setSegments([]);setRequirements([]);setPatterns(null);setSources([]);setCorrectionId(null);setCorrectionText('');setSessionId('');setTurns([]);setAnswer('');setResumeText('');setRole('');setContext('');setQuestions(starterQuestions);setHistory([]);setStage('setup');}

  if (!token) return <main className="shell"><header className="topbar"><span className="brand">✳ interviewcoach</span></header><section className="card auth-card"><div className="kicker">PRIVATE PRACTICE</div><h2>Sign in or create an account</h2><p className="sub">Use an email address and a password of 10–200 characters.</p>
    <form method="post" action={`${API}/auth/login`} noValidate onSubmit={e=>{e.preventDefault();const submitter=(e.nativeEvent as SubmitEvent).submitter;void authenticate(submitter instanceof HTMLButtonElement&&submitter.value==='signup'?'signup':'login')}} aria-busy={busy}>
      <label htmlFor="auth-email">EMAIL</label><input id="auth-email" name="email" required type="email" maxLength={254} autoComplete="username" value={email} aria-invalid={!!authErrors.email} aria-describedby={authErrors.email?'auth-email-error':undefined} onChange={e=>{setEmail(e.target.value);setAuthErrors(old=>({...old,email:undefined}));setNotice('')}}/>
      {authErrors.email&&<p id="auth-email-error" className="notice" role="alert">{authErrors.email}</p>}
      <label htmlFor="auth-password">PASSWORD</label><input id="auth-password" name="password" required type="password" autoComplete="current-password" minLength={10} maxLength={200} value={password} aria-invalid={!!authErrors.password} aria-describedby={authErrors.password?'auth-password-help auth-password-error':'auth-password-help'} onChange={e=>{setPassword(e.target.value);setAuthErrors(old=>({...old,password:undefined}));setNotice('')}}/>
      <p id="auth-password-help" className="sub">10–200 characters. Your password is not trimmed.</p>
      {authErrors.password&&<p id="auth-password-error" className="notice" role="alert">{authErrors.password}</p>}
      {notice&&<p className="notice" role="alert">{notice}</p>}
      <div className="actions"><button type="submit" name="intent" value="signup" formAction={`${API}/auth/signup`} formMethod="post" className="secondary" disabled={busy||!authReady}>Create account</button><button type="submit" name="intent" value="login" formMethod="post" className="primary" disabled={busy||!authReady}>{busy?'Please wait…':'Sign in →'}</button></div>
    </form><noscript>JavaScript is required for secure account creation.</noscript><p className="privacy">Your password is sent over HTTPS and stored as a salted hash.</p></section></main>;

  return <main className="shell">
    <header className="topbar"><a className="brand" href="#" onClick={reset}><span className="brandmark">✳</span> interview<span className="brand-light">coach</span></a><div className="top-note"><span className="secure-dot"/> Your practice stays yours <button className="text-button" onClick={logout}>Sign out</button></div></header>
    <section className="hero"><div className="eyebrow"><span/> A LITTLE PRACTICE GOES A LONG WAY</div><h1>Show up as<br/><em>your best self.</em></h1><p className="intro">A calm place to think out loud, find your stories, and feel ready for what’s next.</p></section>
    <div className="workspace">
      <aside className="side"><div className="side-label">YOUR SESSION</div>{[['01','Set the scene','setup'],['02','Review your plan','outline'],['03','Practice together','interview'],['04','Take it with you','review']].map(([n,label,key])=><div className={`step ${stage===key?'active':''} ${(['setup','outline','interview','review'].indexOf(stage)>['setup','outline','interview','review'].indexOf(key))?'done':''}`} key={n}><span className="stepnum">{n}</span><span>{label}</span></div>)}<div className="side-tip">{history.map(h=><button disabled={busy||listening||transcribing} className="text-button history-item" key={h.id} onClick={()=>{setNotice('');setAnswer('');restoreSession(h.id).catch(e=>setNotice(e.message));}}>{h.role||'General practice'} · {h.status}</button>)}<span>✦</span><p>There’s no perfect answer. The goal is to find the clearest version of <i>your</i> story.</p></div></aside>
      <section className="card">
        {stage==='setup'&&<><div className="card-head"><div><div className="kicker">LET’S GET GROUNDED</div><h2>What are you getting ready for?</h2><p className="sub">A little context helps us make this feel like your interview.</p></div><span className="card-icon">✳</span></div><label>ROLE OR POSITION <span>OPTIONAL</span><input value={role} onChange={e=>setRole(e.target.value)} placeholder="e.g. Product designer at a growing startup"/></label><label>JOB DESCRIPTION OR TOPIC <span>OPTIONAL</span><textarea value={context} onChange={e=>setContext(e.target.value)} placeholder="Paste a job description, or tell us what you’d like to practice…" rows={4}/></label><label className="upload-label">YOUR RESUME <span>OPTIONAL</span><div className="upload"><input type="file" accept=".pdf,.docx,.txt" onChange={e=>readResume(e.target.files?.[0])}/><span className="upload-icon">↑</span><strong>{resume||'Drop a file here, or browse'}</strong><small>PDF, DOCX or TXT · processed for this session</small></div></label>{notice&&<p className="notice">{notice}</p>}<label><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/> I agree to store the supplied context and submitted answers in my account for this practice session.</label><div>{sessionId&&sessionState==='setup'&&<button className="secondary" disabled={busy} onClick={retryOutline}>Retry saved outline</button>}</div><button className="primary" disabled={busy||!consent} onClick={buildOutline}>{busy?'Building…':'Build my interview plan'} <span>→</span></button><p className="privacy">Session saved to your account. <a href="#privacy">Delete it anytime from review.</a></p></>}
        {stage==='outline'&&<><div className="kicker">YOUR PRACTICE PLAN</div><h2>Here’s what we’ll explore.</h2><p className="sub">A first draft, shaped by your context. Edit anything that doesn’t feel right. Starting the interview plays spoken questions; their text goes to Microsoft for voice generation.</p><div className="question-list">{questions.map((q,i)=><div className="question-row" key={i}><span>0{i+1}</span><input value={q} onChange={e=>setQuestions(questions.map((item,j)=>j===i?e.target.value:item))}/><small>{requirements.find((r:any)=>r.id===questionSkills[i])?.skill}<details><summary>Role source</summary>{sources.find((p:any)=>p.id===requirements.find((r:any)=>r.id===questionSkills[i])?.source_id)?.text}</details></small></div>)}</div><p className="sub">Rubric: relevance, structure, specificity, evidence. Each question targets a role requirement.</p><div className="consent"><div><strong>Private camera preview</strong><p>Self-review only. No automated visual analysis or recording.</p></div><label className="switch"><input type="checkbox" checked={camera} onChange={e=>setCamera(e.target.checked)}/><span/></label></div><div className="actions"><button className="secondary" onClick={()=>setStage('setup')}>← Back</button><button className="primary" disabled={!questions.length||busy} onClick={async()=>{try{setBusy(true);const saved=await apiFetch(`${API}/sessions/${sessionId}/questions`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({questions})});if(!saved.ok)throw new Error('Could not save approved outline');const next=await apiFetch(`${API}/sessions/${sessionId}/next`,{method:'POST'});if(!next.ok){await restoreSession(sessionId);throw new Error('Could not select the next question. Use Continue to retry.');}const data=await next.json();setQuestions(qs=>{const copy=[...qs];copy[0]=data.question;return copy;});setActiveQuestionId(data.question_id);setTargetSkill(data.requirement_id);setSessionState('interviewing');setStage('interview');setIndex(0);}catch(e){setNotice(e instanceof Error?e.message:'Could not start session')}finally{setBusy(false)}}}>{busy?'Starting…':'Start practicing'} <span>→</span></button></div>{notice&&<p className="notice">{notice}</p>}</>}
        {stage==='interview'&&<>{(sessionState==='evaluation_pending'||!activeQuestionId)&&<button className="primary" disabled={busy} onClick={retrySession}>Retry saved analysis / continue</button>}<div className="session-top"><div className="kicker">QUESTION {progress}<p>{requirements.find((r:any)=>r.id===targetSkill)?.skill}</p></div><span className="live-pill"><i/> YOUR SPACE</span></div><div className="progress"><i style={{width:`${(index/Math.max(1,questions.length))*100}%`}}/></div><div className="question-stage"><span className="quote-mark">“</span><h2>{questions[index]}</h2><button className="text-button" disabled={listening||transcribing||audioLoading} onClick={speakQuestion}>{audioLoading?'Preparing audio…':speaking?'Replay question':'Hear the question'}</button>{speaking&&<button className="text-button" onClick={stopPlayback}>Stop audio</button>}</div>{camera&&<div className="camera-box"><video ref={videoRef} autoPlay muted playsInline/><div><strong>Private camera preview</strong><p>Use this to check framing and posture yourself. Video is not recorded or sent to the server.</p><button className="text-button" onClick={cameraStream?disableCamera:enableCamera}>{cameraStream?'Turn camera off':'Enable camera preview'}</button></div></div>}<label className="answer-label">TAKE A MOMENT, THEN ANSWER</label><textarea className="answer-box" value={answer} onChange={e=>{setAnswer(e.target.value);setSegments([])}} placeholder="Your answer will appear here. Speak naturally, or type…" rows={6}/>{notice&&<p className="notice">{notice}</p>}<div className="actions"><button className={`secondary ${listening?'recording':''}`} disabled={busy||transcribing} onClick={toggleSpeech}><span className="mic">●</span>{transcribing?'Transcribing…':listening?'Stop recording':'Speak your answer'}</button><button className="primary" onClick={saveAnswer} disabled={!answer.trim()||busy||listening||transcribing||sessionState==='evaluation_pending'}>{busy?'Reviewing…':'Save answer'} <span>→</span></button></div><p className="privacy">Record up to 3 minutes. Audio is transcribed on the server and discarded. Question text is sent to Microsoft for voice generation.</p></>}
        {stage==='review'&&<><div className="kicker">A MOMENT TO REFLECT</div><h2>You showed up. That counts.</h2><button className="text-button" onClick={async()=>{const r=await apiFetch(`${API}/patterns`);if(r.ok)setPatterns(await r.json());}}>View my practice patterns</button>{patterns&&<div className="feedback"><div>{patterns.common_gaps?.map((p:any)=><p key={p.criterion}>{p.criterion}: {p.count} answers with missing or partial evidence</p>)}<p>{patterns.notice}</p></div></div>}<p className="sub">Here’s a recap of your practice. Take what’s useful and leave the rest.</p><div className="review-list">{turns.map((t,i)=><article className="review-item" key={i}><div className="review-q">0{i+1} · {t.question}</div><p className="review-a">“{t.answer}”</p><div className="feedback"><span>✦</span><p>{t.feedback}</p></div></article>)}</div>{evidenceReport&&<section className="recruiter-report"><div className="kicker">HUMAN REVIEW · EVIDENCE ONLY</div><p>{evidenceReport.notice}</p>{evidenceReport.criteria?.flatMap((c:any)=>c.items)?.map((item:any,i:number)=><article key={i}><strong>{item.question}</strong><p>Evidence: “{item.answer_excerpt}”</p>{correctionId===item.question_id?<div><textarea aria-label="Corrected answer" value={correctionText} onChange={e=>setCorrectionText(e.target.value)}/><button disabled={busy||!correctionText.trim()} className="text-button" onClick={async()=>{setBusy(true);try{const r=await apiFetch(`${API}/questions/${item.question_id}/answer`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({transcript:correctionText})});const d=await r.json();if(!r.ok)throw new Error(d.detail);setCorrectionId(null);await restoreSession(sessionId);}catch(e){setNotice(e instanceof Error?e.message:'Could not correct answer');await restoreSession(sessionId).catch(()=>{});}finally{setBusy(false)}}}>Save correction and reassess</button></div>:<button className="text-button" onClick={()=>{setCorrectionId(item.question_id);setCorrectionText(item.transcript)}}>Correct transcript</button>}{item.rubric?.map((c:any)=><div className="feedback" key={c.criterion}><div><strong>{c.criterion}: {c.assessment}</strong><p>{c.quote&&`Evidence: “${c.quote}”`}</p><p>Suggestion: {c.suggestion}</p></div></div>)}</article>)}</section>}<div className="actions"><button className="secondary" onClick={async()=>{const r=await apiFetch(`${API}/sessions/${sessionId}`);const blob=new Blob([JSON.stringify(await r.json(),null,2)],{type:'application/json'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='interview.json';a.click();URL.revokeObjectURL(url);}}>Download session</button><button className="primary" onClick={reset}>New practice <span>→</span></button></div><button className="delete-button" onClick={async()=>{const r=await apiFetch(`${API}/sessions/${sessionId}`,{method:'DELETE'});if(r.ok){await reset();await refreshHistory();}else setNotice('Deletion failed; please retry.')}}>Delete this session and start over</button></>}
      </section>
    </div>
    <footer id="privacy"><span>✳ interviewcoach</span><span>Practice, not a verdict. Your answers are yours.</span><a href="#privacy">Privacy &amp; consent</a></footer>
  </main>;
}
