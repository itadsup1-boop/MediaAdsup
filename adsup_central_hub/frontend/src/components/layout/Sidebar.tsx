import { NavLink } from 'react-router-dom';
import { ChartColumn, UserPlus, Hash, SlidersHorizontal, Newspaper, Users, Clapperboard, Video, PlaySquare,
  ShoppingBag, BrainCircuit, Workflow, UserCog, Monitor, ShieldCheck, Pin, PinOff, ArrowUp, ArrowDown,
  Search, X, PanelLeftClose, PanelLeftOpen, PanelsTopLeft } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useState } from 'react';

const links = [
  { path:'/stats', name:'Thống kê sản lượng', icon:ChartColumn, group:'Quản lý' },
  { path:'/channels', name:'Quản lý kênh', icon:UserPlus, group:'Quản lý', keywords:'đăng ký kênh mới' },
  { path:'/hashtags', name:'Quản lý Hashtag', icon:Hash, group:'Quản lý', keywords:'hashtag tag tiêu đề tiktok sheet' },
  { path:'/edit-studio', name:'Studio dựng video', icon:SlidersHorizontal, group:'Quản lý', keywords:'dạng edit' },
  { path:'/article', name:'Bài báo', icon:Newspaper, group:'Sản xuất' },
  { path:'/facebook', name:'Facebook', icon:Users, group:'Sản xuất' },
  { path:'/news-videos', name:'Video nhà báo', icon:Clapperboard, group:'Sản xuất', admin:true },
  { path:'/tiktok', name:'TikTok', icon:Video, group:'Sản xuất' },
  { path:'/youtube', name:'YouTube Shorts', icon:PlaySquare, group:'Sản xuất' },
  { path:'/affiliate', name:'Video Affiliate', icon:ShoppingBag, group:'Sản xuất', admin:true },
  { path:'/learning', name:'AI tự học', icon:BrainCircuit, group:'Hệ thống', keywords:'hermes' },
  { path:'/flow', name:'Sơ đồ quy trình', icon:Workflow, group:'Hệ thống', admin:true, keywords:'n8n' },
  { path:'/account', name:'Tài khoản và cấu hình', icon:UserCog, group:'Hệ thống' },
  { path:'/admin/chrome-profiles', name:'Hồ sơ Chrome', icon:Monitor, group:'Hệ thống', admin:true, keywords:'profile' },
  { path:'/admin/users', name:'Phân quyền', icon:ShieldCheck, group:'Hệ thống', admin:true, keywords:'người dùng' },
];
const normalize = (s:string) => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/đ/g,'d');

type Props = {
  pins:string[];
  change:(pins:string[])=>void;
  collapsed:boolean;
  toggle:()=>void;
  close:()=>void;
};
export default function Sidebar({pins,change,collapsed,toggle,close}:Props) {
  const {isAdmin} = useAuth();
  const [query,setQuery] = useState('');
  const visible = links.filter(item => (!item.admin || isAdmin)
    && normalize(item.name+' '+(item.keywords ?? '')).includes(normalize(query.trim())));
  const pinned = visible.filter(i=>pins.includes(i.path)).sort((a,b)=>pins.indexOf(a.path)-pins.indexOf(b.path));
  function move(path:string, delta:number) {
    const next=[...pins], index=next.indexOf(path);
    next.splice(index,1);
    next.splice(index+delta,0,path);
    change(next);
  }
  return <>
    <div className="hub-brand">
      <PanelsTopLeft size={23}/><strong>Adsup <span>Central Hub</span></strong>
      <button className="hub-icon desktop-toggle" aria-label={collapsed?'Mở rộng menu':'Thu gọn menu'} onClick={toggle}>
        {collapsed?<PanelLeftOpen size={18}/>:<PanelLeftClose size={18}/>}
      </button>
      <button className="hub-icon mobile-toggle" onClick={close} aria-label="Đóng menu"><X size={19}/></button>
    </div>
    <div className="hub-search">
      <Search size={16}/><input type="search" aria-label="Tìm công cụ" placeholder="Tìm công cụ" value={query}
        onChange={e=>setQuery(e.target.value)} onKeyDown={e=>{if(e.key==='Escape' && query){e.stopPropagation();setQuery('')}}}/>
    </div>
    <nav aria-label="Công cụ">
      {!visible.length && <p>Không có công cụ phù hợp.</p>}
      {['Đã ghim','Quản lý','Sản xuất','Hệ thống'].map(group=>{
        const saved=group==='Đã ghim';
        const items=saved?pinned:visible.filter(item=>item.group===group && !pins.includes(item.path));
        if(!items.length)return null;
        return <section key={group}>
          <h2>{group}</h2>
          {items.map(({path,name,icon:Icon})=>{
            const action = (saved?'Bỏ ghim ':'Ghim ')+name;
            return <div key={path} className="hub-row">
              <NavLink title={name} aria-label={name} to={path} onClick={()=>{setQuery('');close()}}>
                <Icon size={18}/><span>{name}</span>
              </NavLink>
              <div className="hub-actions">
                {saved && !query && pins.length>1 && <>
                  <button aria-label={'Đưa lên '+name} disabled={pins.indexOf(path)===0} onClick={()=>move(path,-1)}><ArrowUp size={14}/></button>
                  <button aria-label={'Đưa xuống '+name} disabled={pins.indexOf(path)===pins.length-1} onClick={()=>move(path,1)}><ArrowDown size={14}/></button>
                </>}
                <button title={action} aria-label={action} onClick={()=>change(saved?pins.filter(p=>p!==path):[...pins,path])}>
                  {saved?<PinOff size={14}/>:<Pin size={14}/>}
                </button>
              </div>
            </div>
          })}
        </section>
      })}
    </nav>
  </>;
}
