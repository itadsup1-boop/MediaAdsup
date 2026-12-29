import { Hash } from 'lucide-react';
import ChannelHashtagsTab from '../features/channels/components/ChannelHashtagsTab';
import '../features/channels/channels.css';

export default function ToolHashtags() {
  return (
    <section className="ch-page">
      <header className="ch-hero">
        <div>
          <h1><Hash size={22} /> Quản lý Hashtag</h1>
          <p>Gắn hashtag tự động theo từng kênh vào tiêu đề đăng TikTok trên Google Sheet.</p>
        </div>
      </header>
      <ChannelHashtagsTab />
    </section>
  );
}
