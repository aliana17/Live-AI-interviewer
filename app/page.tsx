'use client';

import { useEffect, useMemo, useRef, useState } from 'react';

type Stage = 'setup' | 'outline' | 'interview' | 'review';
type Turn = { question: string; answer: string; feedback: string };
const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';
function apiFetch(url: string, init: RequestInit = {}) { const token=typeof window!=='undefined'?localStorage.getItem('coach-token'):null; const headers=new Headers(init.headers); if(token) headers.set('Authorization',`Bearer ${token}`); return fetch(url,{...init,headers}); }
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
  const [sessionId, setSessionId] = useState('');
  const [activeQuestionId, setActiveQuestionId] = useState<number | null>(null);
  const [token, setToken] = useState('');
  const [email, setEmail] = useState(''); const [password, setPassword] = useState('');
  const [evidenceReport,setEvidenceReport]=useState<any>(null);
  const [speaking, setSpeaking] = useState(false);
  const [cameraStream, setCameraStream] = useState<MediaStream | null>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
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
    stopPlayback();
    if (recordingTimer.current) clearTimeout(recordingTimer.current);
    if (recorderRef.current) { recorderRef.current.onstop = null; if (recorderRef.current.state !== 'inactive') recorderRef.current.stop(); }
    micRef.current?.getTracks().forEach(t => t.stop());
  }, [stage, token]);
  useEffect(() => { if (stage === 'interview' && activeQuestionId) void speakQuestion(); }, [stage, activeQuestionId]);

  useEffect(() => {
    setToken(localStorage.getItem('coach-token')||'');
    try { const raw = localStorage.getItem('interview-coach-session'); if (raw) { const s: Saved = JSON.parse(raw); setRole(s.role || ''); setContext(s.context || ''); setResumeText(s.resumeText || ''); setQuestions(s.questions?.length ? s.questions : starterQuestions); setIndex(s.index || 0); setTurns(s.turns || []); setStage(s.stage || 'setup'); setSessionId(s.sessionId || ''); setActiveQuestionId(s.activeQuestionId ?? null); } } catch { localStorage.removeItem('interview-coach-session'); }
  }, []);
  useEffect(() => { if (stage !== 'setup' || turns.length) { const s: Saved = { role, context, resumeText, questions, index, turns, stage, sessionId, activeQuestionId }; localStorage.setItem('interview-coach-session', JSON.stringify(s)); } }, [role, context, resumeText, questions, index, turns, stage, sessionId, activeQuestionId]);
  useEffect(()=>{if(stage==='review'&&sessionId) apiFetch(`${API}/sessions/${sessionId}/evidence-report`).then(r=>r.ok?r.json():null).then(setEvidenceReport).catch(()=>setEvidenceReport(null));},[stage,sessionId]);

  const progress = useMemo(() => `${Math.min(index + 1, questions.length)} of ${questions.length}`, [index, questions.length]);
  async function buildOutline() {
    setBusy(true); setNotice('');
    try {
      const create = await apiFetch(`${API}/sessions`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ role, context, resume_text: resumeText }) });
      if (!create.ok) throw new Error('Could not save session. Is the FastAPI backend running?');
      const created = await create.json(); setSessionId(created.id);
      const response = await apiFetch(`${API}/sessions/${created.id}/outline`, { method: 'POST' });
      const data = await response.json(); if (!response.ok) throw new Error(data.error || 'Could not build an outline');
      setQuestions(data.questions); setStage('outline');
    } catch (error) { setNotice(error instanceof Error ? error.message : 'Could not build an outline'); }
    finally { setBusy(false); }
  }
  async function saveAnswer() {
    if (!answer.trim() || listening || transcribing) return;
    setBusy(true); setNotice('');
    let feedback = '';
    try { if (!activeQuestionId) throw new Error('No active question. Resume the session to continue.'); const response = await apiFetch(`${API}/questions/${activeQuestionId}/answers`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ transcript: answer.trim() }) }); const data = await response.json(); if (!response.ok) throw new Error(data.detail || 'Feedback unavailable'); feedback = data.feedback; }
    catch (error) { setNotice(error instanceof Error ? `${error.message}. Your transcript is kept here; retry submitting it.` : 'Could not save the answer. Retry submitting it.'); setBusy(false); return; }
    setTurns([...turns, { question: questions[index], answer: answer.trim(), feedback }]);
    setAnswer('');
    setListening(false);
    if (sessionId) { try { const response = await apiFetch(`${API}/sessions/${sessionId}/next`, { method: 'POST' }); if(!response.ok) throw new Error('Next question unavailable'); const next = await response.json(); if (next.complete) setStage('review'); else { setActiveQuestionId(next.question_id); setQuestions(qs => { const copy=[...qs]; copy[index+1]=next.question; return copy; }); setIndex(i => i + 1); } } catch { setNotice('Answer saved, but could not fetch the next question. Your session can be resumed.'); setStage('review'); } }
    setBusy(false);
  }
  async function toggleSpeech() {
    if (recorderRef.current?.state === 'recording') { recorderRef.current.stop(); return; }
    if (!activeQuestionId || transcribing || listening) return;
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') { setNotice('Microphone recording needs a supported browser on HTTPS or localhost.'); return; }
    stopPlayback(); setNotice(''); setListening(true);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({audio:true}); micRef.current=stream;
      const mime = ['audio/webm;codecs=opus','audio/mp4','audio/ogg;codecs=opus'].find(t=>MediaRecorder.isTypeSupported(t));
      const recorder = mime ? new MediaRecorder(stream,{mimeType:mime}) : new MediaRecorder(stream); recorderRef.current=recorder;
      const chunks: BlobPart[]=[]; const questionId=activeQuestionId; let size=0;
      recorder.ondataavailable = e=>{if(e.data.size){chunks.push(e.data);size+=e.data.size;if(size>14*1024*1024&&recorder.state==='recording')recorder.stop();}};
      recorder.onstop = async()=>{
        if(recordingTimer.current)clearTimeout(recordingTimer.current);
        stream.getTracks().forEach(t=>t.stop()); micRef.current=null; recorderRef.current=null; setListening(false); setTranscribing(true);
        try {
          const blob=new Blob(chunks,{type:recorder.mimeType}); const form=new FormData(); form.append('file',blob,'answer');
          const response=await apiFetch(`${API}/questions/${questionId}/transcribe`,{method:'POST',body:form}); const data=await response.json();
          if(!response.ok)throw new Error(data.detail||'Transcription failed');
          setAnswer(previous=>[previous,data.text].filter(Boolean).join(' ')); setNotice('Review and correct your transcript, then submit your answer.');
        } catch(e) {setNotice(e instanceof Error?e.message:'Transcription failed. Please record again.');}
        finally{setTranscribing(false);}
      };
      recorder.onerror=()=>{setNotice('Microphone recording failed. Please try again.');if(recorder.state!=='inactive')recorder.stop();stream.getTracks().forEach(t=>t.stop());setListening(false);};
      recorder.start(1000); recordingTimer.current=setTimeout(()=>{if(recorder.state==='recording')recorder.stop();},175000);
    }catch{micRef.current?.getTracks().forEach(t=>t.stop());setListening(false);setNotice('Could not access the microphone. Check permission and try again.');}
  }
  async function reset() { if (sessionId) await apiFetch(`${API}/sessions/${sessionId}`, { method: 'DELETE' }).catch(()=>{}); setSessionId(''); setActiveQuestionId(null); setStage('setup'); setTurns([]); setIndex(0); setAnswer(''); setNotice(''); setRole(''); setContext(''); setResume(''); setResumeText(''); setQuestions(starterQuestions); localStorage.removeItem('interview-coach-session'); }

  async function readResume(file?: File) { if (!file) return; setResume(file.name); setNotice(''); try { const form = new FormData(); form.append('file', file); const response = await apiFetch(`${API}/documents/extract`, { method: 'POST', body: form }); const data = await response.json(); if (!response.ok) throw new Error(data.detail || 'Could not read document'); setResumeText(data.text); } catch (e) { setResume(''); setNotice(e instanceof Error ? e.message : 'Could not read document'); } }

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
  async function enableCamera() { try { const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false }); setCameraStream(stream); if (videoRef.current) videoRef.current.srcObject = stream; } catch { setNotice('Camera permission was not granted. You can continue without camera coaching.'); } }
  function disableCamera() { cameraStream?.getTracks().forEach(t => t.stop()); setCameraStream(null); }

  async function authenticate(mode: 'login'|'signup') { try { const r=await fetch(`${API}/auth/${mode}`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email,password})}); const d=await r.json(); if(!r.ok) throw new Error(d.detail||'Could not sign in'); localStorage.setItem('coach-token',d.access_token); setToken(d.access_token); } catch(e) { setNotice(e instanceof Error?e.message:'Authentication failed'); } }

  if (!token) return <main className="shell"><header className="topbar"><span className="brand">✳ interviewcoach</span></header><section className="card auth-card"><div className="kicker">PRIVATE PRACTICE</div><h2>Sign in to your practice space</h2><p className="sub">Sessions are tied to your account. Use a long, unique password.</p><label>EMAIL<input type="email" value={email} onChange={e=>setEmail(e.target.value)} /></label><label>PASSWORD<input type="password" value={password} onChange={e=>setPassword(e.target.value)} /></label>{notice&&<p className="notice">{notice}</p>}<div className="actions"><button className="secondary" onClick={()=>authenticate('signup')}>Create account</button><button className="primary" onClick={()=>authenticate('login')}>Sign in →</button></div><p className="privacy">Local prototype auth. Configure AUTH_SECRET before deployment.</p></section></main>;

  return <main className="shell">
    <header className="topbar"><a className="brand" href="#" onClick={reset}><span className="brandmark">✳</span> interview<span className="brand-light">coach</span></a><div className="top-note"><span className="secure-dot"/> Your practice stays yours <button className="text-button" onClick={()=>{localStorage.removeItem('coach-token');setToken('')}}>Sign out</button></div></header>
    <section className="hero"><div className="eyebrow"><span/> A LITTLE PRACTICE GOES A LONG WAY</div><h1>Show up as<br/><em>your best self.</em></h1><p className="intro">A calm place to think out loud, find your stories, and feel ready for what’s next.</p></section>
    <div className="workspace">
      <aside className="side"><div className="side-label">YOUR SESSION</div>{[['01','Set the scene','setup'],['02','Review your plan','outline'],['03','Practice together','interview'],['04','Take it with you','review']].map(([n,label,key])=><div className={`step ${stage===key?'active':''} ${(['setup','outline','interview','review'].indexOf(stage)>['setup','outline','interview','review'].indexOf(key))?'done':''}`} key={n}><span className="stepnum">{n}</span><span>{label}</span></div>)}<div className="side-tip"><span>✦</span><p>There’s no perfect answer. The goal is to find the clearest version of <i>your</i> story.</p></div></aside>
      <section className="card">
        {stage==='setup'&&<><div className="card-head"><div><div className="kicker">LET’S GET GROUNDED</div><h2>What are you getting ready for?</h2><p className="sub">A little context helps us make this feel like your interview.</p></div><span className="card-icon">✳</span></div><label>ROLE OR POSITION <span>OPTIONAL</span><input value={role} onChange={e=>setRole(e.target.value)} placeholder="e.g. Product designer at a growing startup"/></label><label>JOB DESCRIPTION OR TOPIC <span>OPTIONAL</span><textarea value={context} onChange={e=>setContext(e.target.value)} placeholder="Paste a job description, or tell us what you’d like to practice…" rows={4}/></label><label className="upload-label">YOUR RESUME <span>OPTIONAL</span><div className="upload"><input type="file" accept=".pdf,.docx,.txt" onChange={e=>readResume(e.target.files?.[0])}/><span className="upload-icon">↑</span><strong>{resume||'Drop a file here, or browse'}</strong><small>PDF, DOCX or TXT · processed for this session</small></div></label>{notice&&<p className="notice">{notice}</p>}<button className="primary" disabled={busy} onClick={buildOutline}>{busy?'Building…':'Build my interview plan'} <span>→</span></button><p className="privacy">Session saved to your account. <a href="#privacy">Delete it anytime from review.</a></p></>}
        {stage==='outline'&&<><div className="kicker">YOUR PRACTICE PLAN</div><h2>Here’s what we’ll explore.</h2><p className="sub">A first draft, shaped by your context. Edit anything that doesn’t feel right.</p><div className="question-list">{questions.map((q,i)=><div className="question-row" key={i}><span>0{i+1}</span><input value={q} onChange={e=>setQuestions(questions.map((item,j)=>j===i?e.target.value:item))}/><button aria-label="Remove question" onClick={()=>setQuestions(questions.filter((_,j)=>j!==i))}>×</button></div>)}</div><button className="text-button" onClick={()=>setQuestions([...questions,'Tell me more about a moment that changed how you approach your work.'])}>＋ Add a question</button><div className="consent"><div><strong>Camera coaching</strong><p>Optional notes on visible movement, for your reflection only. No emotion or personality guesses.</p></div><label className="switch"><input type="checkbox" checked={camera} onChange={e=>setCamera(e.target.checked)}/><span/></label></div><div className="actions"><button className="secondary" onClick={()=>setStage('setup')}>← Back</button><button className="primary" disabled={!questions.length||busy} onClick={async()=>{try{setBusy(true);const saved=await apiFetch(`${API}/sessions/${sessionId}/questions`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({questions})});if(!saved.ok)throw new Error('Could not save approved outline');const next=await apiFetch(`${API}/sessions/${sessionId}/next`,{method:'POST'});if(!next.ok)throw new Error('Could not start interview');const data=await next.json();setQuestions(qs=>{const copy=[...qs];copy[0]=data.question;return copy;});setActiveQuestionId(data.question_id);setStage('interview');setIndex(0);}catch(e){setNotice(e instanceof Error?e.message:'Could not start session')}finally{setBusy(false)}}}>{busy?'Starting…':'Start practicing'} <span>→</span></button></div>{notice&&<p className="notice">{notice}</p>}</>}
        {stage==='interview'&&<><div className="session-top"><div className="kicker">QUESTION {progress}</div><span className="live-pill"><i/> YOUR SPACE</span></div><div className="progress"><i style={{width:`${(index/questions.length)*100}%`}}/></div><div className="question-stage"><span className="quote-mark">“</span><h2>{questions[index]}</h2><button className="text-button" disabled={listening||transcribing||audioLoading} onClick={speakQuestion}>{audioLoading?'Preparing audio…':speaking?'Replay question':'Hear the question'}</button>{speaking&&<button className="text-button" onClick={stopPlayback}>Stop audio</button>}</div>{camera&&<div className="camera-box"><video ref={videoRef} autoPlay muted playsInline/><div><strong>Private camera preview</strong><p>Use this to check framing and posture yourself. Video is not recorded or sent to the server.</p><button className="text-button" onClick={cameraStream?disableCamera:enableCamera}>{cameraStream?'Turn camera off':'Enable camera preview'}</button></div></div>}<label className="answer-label">TAKE A MOMENT, THEN ANSWER</label><textarea className="answer-box" value={answer} onChange={e=>setAnswer(e.target.value)} placeholder="Your answer will appear here. Speak naturally, or type…" rows={6}/>{notice&&<p className="notice">{notice}</p>}<div className="actions"><button className={`secondary ${listening?'recording':''}`} disabled={busy||transcribing} onClick={toggleSpeech}><span className="mic">●</span>{transcribing?'Transcribing…':listening?'Stop recording':'Speak your answer'}</button><button className="primary" onClick={saveAnswer} disabled={!answer.trim()||busy||listening||transcribing}>{busy?'Reviewing…':'Save answer'} <span>→</span></button></div><p className="privacy">Record up to 3 minutes. Audio is transcribed on the server and discarded. Question text is sent to Microsoft for voice generation.</p></>}
        {stage==='review'&&<><div className="kicker">A MOMENT TO REFLECT</div><h2>You showed up. That counts.</h2><p className="sub">Here’s a recap of your practice. Take what’s useful and leave the rest.</p><div className="review-list">{turns.map((t,i)=><article className="review-item" key={i}><div className="review-q">0{i+1} · {t.question}</div><p className="review-a">“{t.answer}”</p><div className="feedback"><span>✦</span><p>{t.feedback}</p></div></article>)}</div>{evidenceReport&&<section className="recruiter-report"><div className="kicker">HUMAN REVIEW · EVIDENCE ONLY</div><p>{evidenceReport.notice}</p>{evidenceReport.criteria?.[0]?.items?.map((item:any,i:number)=><article key={i}><strong>{item.question}</strong><p>Evidence: “{item.answer_excerpt}”</p></article>)}</section>}<div className="actions"><button className="secondary" onClick={()=>{setStage('interview');setIndex(0)}}>Practice again</button><button className="primary" onClick={reset}>Start fresh <span>→</span></button></div><button className="delete-button" onClick={reset}>Delete this session and start over</button></>}
      </section>
    </div>
    <footer id="privacy"><span>✳ interviewcoach</span><span>Practice, not a verdict. Your answers are yours.</span><a href="#privacy">Privacy &amp; consent</a></footer>
  </main>;
}
