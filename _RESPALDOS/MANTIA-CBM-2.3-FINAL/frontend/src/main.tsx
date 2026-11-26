import { Component, createRef, type ReactNode, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import Markdown from 'react-markdown'
import gfm from 'remark-gfm'
import { Activity, ArrowRight, ArrowUpRight, AudioLines, Boxes, ChevronRight, CircleGauge, Cpu, Droplet, History, LayoutDashboard, Menu, MessageSquare, Plus, Radio, Send, Settings, Thermometer, X } from 'lucide-react'
import './styles.css'

type Page = 'Inicio' | 'Asistente CBM' | 'Especialidades' | 'Historial de consultas'
type Message = { role: 'user' | 'assistant'; content: string }
type Thread = { createdAt?: string; id: string; messages: Message[] }
const links = [['Inicio', LayoutDashboard], ['Asistente CBM', MessageSquare], ['Especialidades', Boxes], ['Historial de consultas', History]] as const
const topics = [
  [AudioLines, 'Análisis de vibraciones', '¿Cómo interpretar un aumento de vibraciones?', 'Interpreta patrones de movimiento y posibles desequilibrios.'],
  [Thermometer, 'Termografía industrial', '¿Cómo interpretar una anomalía térmica en un motor?', 'Localiza anomalías térmicas en equipos y conexiones.'],
  [Droplet, 'Lubricación y análisis de aceites', '¿Qué revela el análisis de aceite de un reductor?', 'Evalúa contaminación, desgaste y estado del lubricante.'],
  [Activity, 'Monitoreo de condición', '¿Qué variables monitorear en una bomba centrífuga?', 'Selecciona variables para seguir la condición de un activo.'],
  [Settings, 'Diagnóstico de maquinaria', '¿Cómo distinguir un síntoma de una falla confirmada?', 'Relaciona síntomas, causas probables y comprobaciones.'],
] as const
const suggestions = ['¿Qué es el mantenimiento basado en condición?', topics[0][2], topics[3][2], '¿Qué diferencia existe entre CBM y mantenimiento predictivo?']
const storageKey = 'mantia.sessions.v1'
function isThread(entry: unknown): entry is Thread {
  if (!entry || typeof entry !== 'object') return false
  const thread = entry as Partial<Thread>
  return typeof thread.id === 'string' && Array.isArray(thread.messages) &&
    thread.messages.every(m => m && ['user', 'assistant'].includes(m.role) && typeof m.content === 'string')
}

function readThreads(): Thread[] {
  try {
    const entries: unknown = JSON.parse(sessionStorage.getItem(storageKey) || '[]')
    return Array.isArray(entries) ? entries.filter(isThread) : []
  } catch { return [] }
}

function persistThreads(threads: Thread[]) {
  try {
    const existing: unknown = JSON.parse(sessionStorage.getItem(storageKey) || '[]')
    if (Array.isArray(existing)) {
      // Retain unrecognized entries when updating conversations we can read.
      sessionStorage.setItem(storageKey, JSON.stringify([...threads, ...existing.filter(entry => !isThread(entry))]))
    }
  } catch { /* Leave the original storage intact and continue in memory. */ }
}

// Measure before React inserts a reply, while scrollHeight still describes the old list.
class Transcript extends Component<{children: ReactNode}> {
  private list = createRef<HTMLDivElement>()

  componentDidMount() {
    this.scrollToLatest()
  }

  getSnapshotBeforeUpdate() {
    const list = this.list.current
    return !!list && list.scrollHeight - list.clientHeight - list.scrollTop <= 8
  }

  componentDidUpdate(_props: Readonly<{children: ReactNode}>, _state: unknown, wasAtEnd: boolean) {
    if (wasAtEnd) this.scrollToLatest()
  }

  private scrollToLatest() {
    const list = this.list.current
    if (list) list.scrollTop = list.scrollHeight
  }

  render() {
    return <div ref={this.list} className="transcript" aria-label="Conversación">{this.props.children}</div>
  }
}

function App() {
  const [page, setPage] = useState<Page>('Inicio')
  const [menu, setMenu] = useState(false)
  const [threads, setThreads] = useState(readThreads)
  const [id, setId] = useState(() => threads[0]?.id || crypto.randomUUID())
  const [draft, setDraft] = useState('')
  const [pending, setPending] = useState(false)
  const busy = useRef(false)
  const [error, setError] = useState('')
  const [api, setApi] = useState<boolean | null>(null)
  const [model, setModel] = useState<{model:string; available:boolean} | null>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const messages = threads.find(t => t.id === id)?.messages || []
  const count = threads.reduce((n,t) => n + t.messages.filter(m => m.role === 'user').length, 0)
  const apiLabel = api === null ? 'Comprobando' : api ? 'Conectada' : 'Sin conexión'
  const modelLabel = model ? model.available ? 'Disponible' : 'No disponible' : 'Sin verificar'
  useEffect(() => {
    const controller = new AbortController()
    async function refresh() {
      try {
        const r = await fetch('/api/status', {signal: controller.signal})
        if (!r.ok) throw Error()
        const data = await r.json()
        if (typeof data.available !== 'boolean' || typeof data.model !== 'string') throw Error()
        setModel(data); setApi(true)
      } catch { if (!controller.signal.aborted) { setApi(false); setModel(null) } }
    }
    void refresh()
    const timer = setInterval(refresh, 15000)
    return () => {controller.abort(); clearInterval(timer)}
  }, [])
  useEffect(() => { persistThreads(threads) }, [threads])
  useEffect(() => {if (!menu) return
    const close = (e:KeyboardEvent) => {if (e.key === 'Escape') setMenu(false)}
    window.addEventListener('keydown',close); return () => window.removeEventListener('keydown',close)
  }, [menu])
  function go(next:Page) {setPage(next); setMenu(false)}
  function openChat(question?:string) {go('Asistente CBM'); if(question && !busy.current) setDraft(question); requestAnimationFrame(() => input.current?.focus({preventScroll:true}))}
  function newChat() {if(busy.current) return; setId(crypto.randomUUID()); setDraft(''); setError(''); openChat()}
  function update(list:Message[]) {
    setThreads(old => {
      if (!list.length) return old.filter(t => t.id !== id)
      const previous = old.find(t => t.id === id)
      const thread = previous || { id, createdAt: new Date().toISOString() }
      return [{ ...thread, messages: list }, ...old.filter(t => t.id !== id)]
    })
  }
  async function send(text:string) {
    if (busy.current || !text.trim()) return
    busy.current = true; setPending(true); setError(''); setDraft('')
    const list:Message[] = [...messages,{role:'user',content:text.trim()}]
    update(list)
    try {
      const r = await fetch('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({messages:list})})
      const data = await r.json().catch(() => ({}))
      if (!r.ok) throw Error(typeof data.detail === 'string' ? data.detail : 'No se pudo consultar el backend.')
      if (data?.message?.role !== 'assistant' || typeof data.message.content !== 'string' || !data.message.content.trim()) throw Error('El modelo devolvió una respuesta vacía.')
      update([...list,data.message])
    } catch(e) {
      update(messages); setDraft(text)
      setError(e instanceof TypeError ? 'Sin conexión con FastAPI. Verifica el servicio y vuelve a enviar.' : e instanceof Error ? e.message : 'No se pudo enviar la consulta.')
    } finally {
      busy.current = false
      setPending(false)
      requestAnimationFrame(() => input.current?.focus({preventScroll:true}))
    }
  }
  const cards = <div className="topics">{topics.map(([Icon,title,q,description]) => <button key={title} disabled={pending} onClick={() => openChat(q)}><Icon/><span className="topic-copy"><strong>{title}</strong><small>{description}</small></span><ChevronRight size={17}/></button>)}</div>
  return <div className="shell">
    {menu && <button className="scrim" aria-label="Cerrar menú" onClick={() => setMenu(false)}/>}
    <aside className={menu?'open':''}><div className="brand"><span className="brand-icon"><AudioLines/></span>MANTIA<span className="accent">-CBM</span></div>
      <button className="close" aria-label="Cerrar menú" onClick={() => setMenu(false)}><X/></button>
      <nav aria-label="Navegación principal" id="main-navigation">{links.map(([label,Icon]) => <button aria-current={page===label?'page':undefined} key={label} onClick={() => go(label)}><Icon size={19}/>{label}</button>)}</nav>
      <div className="systems"><strong>Conexiones locales</strong><p><i className={api?'ok':''}/>API <b>{apiLabel}</b></p><p><i className={model?.available?'ok':''}/>Ollama <b>{modelLabel}</b></p></div>
    </aside>
    <main><header><button className="mobile" aria-label="Abrir navegación" aria-controls="main-navigation" aria-expanded={menu} onClick={() => setMenu(true)}><Menu/></button><LayoutDashboard size={17}/> Plataforma CBM <ChevronRight size={15}/> <strong>{page}</strong></header>
    <section className={'workspace '+(page==='Asistente CBM'?'chat':'')}>
    {page==='Inicio' && <><div className="hero"><div><h1>Centro de Inteligencia<br/>de Mantenimiento</h1><p>Consulta condiciones de operación y analiza síntomas de maquinaria con tu asistente técnico local.</p><button className="primary" onClick={() => openChat()}>Abrir asistente CBM <ArrowRight size={18}/></button></div><div className="blueprint" aria-hidden="true"><div className="wheel"><div/></div></div></div>
      <div className="metrics">{[[Radio,'Conexión API',apiLabel],[Cpu,'Modelo Ollama',model?.model || 'Sin verificar'],[MessageSquare,'Consultas de la sesión',String(count)]].map(([I,label,value],i) => {const Icon=I as typeof Cpu;return <div className="metric" key={String(label)}><Icon/><div><small>{String(label)}</small><strong>{String(value)}</strong></div>{i===1 && <span className="tag">{modelLabel}</span>}</div>})}</div>
      <h2>Especialidades</h2>{cards}</>}
    {page==='Especialidades' && <><h1>Especialidades</h1><p>Selecciona un área para preparar una consulta técnica.</p>{cards}</>}
    {page==='Historial de consultas' && <><h1>Historial de consultas</h1>{!count && <p>Las conversaciones de esta pestaña aparecerán aquí al completar tu primera consulta.</p>}{threads.filter(t => t.messages.length).map(t => {
      const exchanges = t.messages.filter(m => m.role === 'assistant').length
      const date = t.createdAt && new Date(t.createdAt)
      return <button className="history" disabled={pending} key={t.id} onClick={() => {
        setId(t.id); setDraft(''); setError(''); openChat()
      }}><History/><span><strong>{t.messages[0].content}</strong><small>
        {date && Number.isFinite(date.getTime()) && <time dateTime={t.createdAt}>{date.toLocaleString('es-PE', {dateStyle:'medium', timeStyle:'short'})} · </time>}
        {exchanges} {exchanges === 1 ? 'intercambio' : 'intercambios'}
      </small></span><ChevronRight/></button>
    })}</>}
    {page==='Asistente CBM' && <><div className="chathead"><h1>Asistente CBM</h1><button disabled={pending} onClick={newChat}><Plus size={17}/>Nueva conversación</button></div>
      <Transcript key={id}>{!messages.length && <div className="starters"><CircleGauge size={36}/><h2>¿Qué condición quieres analizar?</h2><div>{suggestions.map(q=><button key={q} onClick={()=>void send(q)}>{q}<ArrowUpRight size={18}/></button>)}</div></div>}
      {messages.map((m,i)=><article className={m.role} key={i}><strong>{m.role==='user'?'Tú':'MANTIA-CBM'}</strong><div className="prose"><Markdown remarkPlugins={[gfm]}>{m.content}</Markdown></div></article>)}
      {pending && <p className="generation" role="status"><Cpu size={18}/> MANTIA-CBM está generando la respuesta…</p>}{error && <p className="error" role="alert"><strong>Consulta pendiente</strong><br/>{error}</p>}</Transcript>
      <form onSubmit={e=>{e.preventDefault();void send(draft)}}><textarea ref={input} aria-label="Consulta técnica" placeholder="Escribe tu consulta técnica…" value={draft} disabled={pending} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void send(draft)}}}/><button className="primary" aria-label="Enviar consulta" disabled={pending||!draft.trim()}><Send size={19}/></button></form><small>Enter para enviar · Shift + Enter para una nueva línea</small></>}
    </section></main></div>
}

createRoot(document.getElementById('root')!).render(<App/>)
