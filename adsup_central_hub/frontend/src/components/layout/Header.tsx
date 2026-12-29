import { useEffect, useState } from 'react';
import { LogOut, Menu, Settings2, ChartNoAxesColumn } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { apiRequestJson } from '../../api/http';

export default function Header({menu, customize}:{menu:()=>void;customize:()=>void}) {
  const {user,isAdmin,logout}=useAuth();
  const navigate=useNavigate();
  const [stats,setStats]=useState<{today?:{total:number};all_time?:{total:number}}>();
  useEffect(()=>{
    let live=true;
    const refresh=async()=>{
      try {
        const {ok,data}=await apiRequestJson<NonNullable<typeof stats>>('/api/stats/production',{method:'GET'});
        if(live)setStats(ok && data?data:undefined);
      }catch{if(live)setStats(undefined)}
    };
    void refresh();
    const timer=setInterval(refresh,20000);
    return ()=>{live=false;clearInterval(timer)};
  },[]);
  return <header className="hub-top">
    <button className="hub-icon mobile-toggle" aria-label="Mở menu" onClick={menu}><Menu size={20}/></button>
    <Link className="hub-summary" to="/stats" aria-label="Xem sản lượng">
      <ChartNoAxesColumn size={18}/>Hôm nay <strong>{stats?.today?.total?.toLocaleString('vi-VN') ?? '—'}</strong>
      <span>Lũy kế <strong>{stats?.all_time?.total?.toLocaleString('vi-VN') ?? '—'}</strong></span>
    </Link>
    <button className="hub-custom" onClick={customize} aria-label="Tùy chỉnh giao diện"><Settings2 size={17}/><span>Tùy chỉnh</span></button>
    <div className="hub-user"><b>{(user?.name || user?.username || '').slice(0,1).toUpperCase()}</b>
      <span>{user?.name || user?.username}<small>{isAdmin?'Quản trị viên':'Thành viên'}</small></span>
    </div>
    <button title="Đăng xuất" className="hub-icon" aria-label="Đăng xuất" onClick={async()=>{await logout();navigate('/login',{replace:true})}}><LogOut size={17}/></button>
  </header>
}
