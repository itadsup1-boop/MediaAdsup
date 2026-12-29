import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useLocation } from 'react-router-dom';
import { Check, X } from 'lucide-react';
import Header from './Header';
import Sidebar from './Sidebar';

const colors = { 'Xanh biển':'#2055c9','Xanh ngọc':'#08756d','Chàm':'#5546b8', 'Đất nung':'#aa441f' };
const defaults={color:colors['Xanh biển'],compact:false,collapsed:false,pins:[] as string[],width:256};
function load(key:string){
  try{
    const value=JSON.parse(localStorage.getItem(key) || 'null');
    if(value && Array.isArray(value.pins) && Object.values(colors).includes(value.color)){
      return {
        color:String(value.color),
        compact:value.compact===true,
        collapsed:value.collapsed===true,
        width: Math.max(240,Math.min(320,Number(value.width)||defaults.width)),
        pins:[...new Set<string>(value.pins.filter((path:unknown)=>typeof path==='string'))],
      };
    }
  }catch{ /* storage unavailable */ }
  return defaults;
}
export default function Workspace({children,username}:{children:ReactNode;username:string}){
  const key='adsup.layout.v1.'+username;
  const [settings,setSettings]=useState(()=>load(key));
  const [draft,setDraft]=useState(settings);
  const [editing,setEditing]=useState(false);
  const prefs=useRef<HTMLDialogElement>(null);
  const drawer=useRef<HTMLDialogElement>(null);
  const view=editing?draft:settings;
  const {pathname}=useLocation();
  const main=useRef<HTMLElement>(null);
  useEffect(()=>{main.current?.scrollTo(0,0);drawer.current?.close()},[pathname]);
  useEffect(()=>{
    const media=matchMedia('(min-width: 961px)');
    const close=()=>{if(media.matches)drawer.current?.close()};
    media.addEventListener('change',close);
    return ()=>media.removeEventListener('change',close);
  },[]);
  function save(patch:Partial<typeof defaults>){
    const next={...settings,...patch};
    setSettings(next);
    try{localStorage.setItem(key,JSON.stringify(next))}catch{ /* keep in memory */ }
  }
  const sidebar=<Sidebar pins={settings.pins} change={pins=>save({pins})} collapsed={settings.collapsed}
    toggle={()=>save({collapsed:!settings.collapsed})} close={()=>drawer.current?.close()}/>;
  return <div className="hub" data-page={pathname.slice(1)} data-compact={view.compact} data-collapsed={view.collapsed}
    style={{'--brand':view.color,'--navwidth':view.width+'px'} as React.CSSProperties}>
    <a className="skip-link" href="#main-content">Đến nội dung</a>
    <aside className="hub-side">{sidebar}</aside>
    <dialog ref={drawer} className="hub-drawer" aria-label="Điều hướng" onClick={e=>{if(e.target===drawer.current)drawer.current.close()}}>
      <div className="hub-side">{sidebar}</div>
    </dialog>
    <Header menu={()=>drawer.current?.showModal()} customize={()=>{setDraft(settings);setEditing(true);prefs.current?.showModal()}}/>
    <main ref={main} className="main-content" id="main-content" tabIndex={-1}>{children}</main>
    <dialog className="hub-prefs" ref={prefs} onClose={()=>setEditing(false)} aria-label="Tùy chỉnh giao diện">
      <form method="dialog" onSubmit={e=>{if((e.nativeEvent as SubmitEvent).submitter?.getAttribute('value')==='apply')save(draft)}}>
        <header><h2>Tùy chỉnh giao diện</h2><button className="hub-icon" aria-label="Đóng"><X size={19}/></button></header>
        <p>Lưu riêng cho tài khoản này trên trình duyệt hiện tại.</p>
        <fieldset><legend>Màu nhấn</legend><div className="hub-options">
          {Object.entries(colors).map(([label,color])=><button type="button" key={color} title={label} aria-label={label}
            style={{background:color}} aria-pressed={draft.color===color} onClick={()=>setDraft({...draft,color})}>
            {draft.color===color && <Check size={18}/>}</button>)}</div></fieldset>
        <fieldset><legend>Mật độ hiển thị</legend><div className="hub-options">
          {['Thoáng','Gọn'].map((label,i)=><button type="button" key={label} aria-pressed={draft.compact===Boolean(i)}
            onClick={()=>setDraft({...draft,compact:Boolean(i)})}>{label}</button>)}</div></fieldset>
        <label className="hub-width">Chiều rộng menu · {draft.width} px
          <input type="range" min="240" max="320" step="4" value={draft.width} onChange={e=>setDraft({...draft,width:Number(e.target.value),collapsed:false})}/></label>
        <p>Dùng biểu tượng ghim cạnh tên công cụ để đưa lên đầu menu. Dùng mũi tên để đổi thứ tự.</p>
        <footer><button type="button" onClick={()=>setDraft({...defaults,pins:settings.pins})}>Mặc định</button>
        <button>Hủy</button><button value="apply">Lưu</button></footer>
      </form>
    </dialog>
  </div>
}
