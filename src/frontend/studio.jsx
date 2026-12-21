import React from 'react'
import { createRoot } from 'react-dom/client'
import { flushSync } from 'react-dom'
import { Button } from './components/ui/button'
import { Card } from './components/ui/card'
import { Input } from './components/ui/input'
import { Spinner } from './components/ui/spinner'
import {
  ScanFace,
  SlidersHorizontal,
  Video,
  Focus,
  Settings2,
  Timer,
  Gauge,
  Download,
  Maximize,
  History,
  ChartNoAxesCombined,
  CircleHelp,
  Trophy,
  UserRound,
  ImagePlus,
  Image,
  Orbit,
  ChevronLeft,
  ChevronRight,
  ScanEye,
  PanelsTopLeft,
} from 'lucide-react'

const tabs = [
  ['studio', PanelsTopLeft, 'Thử nghiệm'],
  ['history', History, 'Phiên đã lưu'],
  ['metrics', ChartNoAxesCombined, 'Chỉ số của tôi'],
  ['ranks', Trophy, 'Xếp hạng'],
]

function Navigation() {
  return (
    <div className="wrap bar">
      <div className="brand">
        <ScanEye />
        Gaze<span>Lab</span>
      </div>
      <nav aria-label="Điều hướng">
        {tabs.map(([id, Icon, label]) => (
          <Button
            variant="ghost"
            id={id}
            aria-label={label}
            title={label}
            key={id}
            className={id === 'studio' ? 'active' : ''}
          >
            <Icon />
            {label}
            {id === 'history' && <small id="count">0</small>}
          </Button>
        ))}
        {BENCHMARK_ENABLED && (
          <Button variant="ghost" aria-label="Benchmark" title="Benchmark"
            onClick={() => location.assign('/benchmark.html')}>
            <Gauge />Benchmark
          </Button>
        )}
      </nav>
      <div className="account">
        <Button
          variant="ghost"
          size="icon"
          id="help"
          aria-label="Hướng dẫn"
          title="Hướng dẫn"
          aria-haspopup="dialog"
        >
          <CircleHelp />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          id="avatar"
          aria-label="Hồ sơ người chơi"
          aria-haspopup="dialog"
        >
          <UserRound />
        </Button>
      </div>
    </div>
  )
}

function Preview() {
  return (
    <Card className="preview gap-0 py-0">
      <div className="row tools">
        <div className="modes" role="group" aria-label="Kiểu thử nghiệm">
          <Button variant="ghost" id="stillMode" aria-pressed="true">
            <Image />
            Ảnh tĩnh
          </Button>
          <Button variant="ghost" id="dotMode" aria-pressed="false">
            <Orbit />
            Ảnh động
          </Button>
        </div>
        <Button variant="outline" id="change">
          <ImagePlus />
          Đổi ảnh
        </Button>
        <span id="playMode" role="status" hidden>
          Luyện tập
        </span>
        <div id="speedControl" hidden>
          <label htmlFor="dotSpeed">Tốc độ</label>
          <input
            id="dotSpeed"
            type="range"
            min="200"
            max="2000"
            step="100"
            defaultValue="1000"
            aria-label="Thời gian hiển thị mỗi chấm"
            aria-valuetext="1 giây mỗi chấm"
          />
          <output htmlFor="dotSpeed" id="speedValue">
            1 giây/chấm
          </output>
        </div>
      </div>
      <input
        type="file"
        id="file"
        accept="image/jpeg,image/png,image/webp"
        hidden
      />
      <div
        className="frame"
        id="previewFrame"
        role="group"
        aria-label="Xem trước"
      >
        <img id="image" src="/fuji.png" alt="Hoàng hôn bên hồ" />
        <span id="previewDot" className="redDot" hidden />
        <div id="rankScene" aria-hidden="true" hidden />
        <Button
          className="arrow"
          variant="ghost"
          id="prevMode"
          aria-label="Ảnh trước"
        >
          <ChevronLeft />
        </Button>
        <Button
          className="arrow"
          variant="ghost"
          id="nextMode"
          aria-label="Ảnh tiếp theo"
        >
          <ChevronRight />
        </Button>
      </div>
    </Card>
  )
}

function Studio() {
  return (
    <div className="grid">
      <Preview />
      <Settings />
    </div>
  )
}

// The session controller attaches camera, storage and fullscreen handlers once.
export function mountStudio() {
  flushSync(() => {
    createRoot(document.getElementById('navigation')).render(<Navigation />)
    createRoot(document.getElementById('home')).render(<Studio />)
  })
}

function Settings() {
  return (
    <Card className="setup gap-0 py-0">
      <h2>
        <SlidersHorizontal />
        Thiết lập phiên
      </h2>
      <div className="row" id="engineRow" hidden>
        <label htmlFor="engine">Xử lý</label>
        <select id="engine" aria-describedby="engineHint">
          <option value="iris">Mống mắt + p06</option>
          <option value="backend">Máy chủ</option>
        </select>
      </div>
      <p id="engineHint" hidden>
        Ảnh hai mắt sẽ được gửi đến máy chủ để dự đoán.
      </p>
      <div className="row">
        <b>
          <span id="led"></span>Webcam
        </b>
        <Button variant="ghost" id="cancel" hidden>
          Tắt camera
        </Button>
      </div>
      <div id="ready">
        <ScanFace className="face-guide" aria-hidden="true" />
        <video muted playsInline autoPlay></video>
        <Button variant="ghost" id="start">
          <Video />
          Bật webcam
        </Button>
      </div>
      <p id="feedback" role="status">
        Bật webcam rồi đặt khuôn mặt vào giữa khung.
      </p>
      <div className="row">
        <b>
          <Focus />
          Hiệu chỉnh
        </b>
        <Button
          variant="ghost"
          id="manage"
          aria-label="Quản lý hiệu chỉnh"
          title="Quản lý hiệu chỉnh"
        >
          <Settings2 />
        </Button>
      </div>
      <div id="picker">
        <Button
          variant="ghost"
          id="pointChoice"
          aria-haspopup="listbox"
          aria-expanded="false"
          aria-controls="points"
        >
          <span id="pointLabel">9 điểm</span>
          <svg
            width="18"
            height="18"
            viewBox="0 0 20 20"
            fill="none"
            aria-hidden="true"
          >
            <path
              d="m5 8 5 5 5-5"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
            />
          </svg>
        </Button>
        <div id="pointMenu" hidden>
          <div id="points" role="listbox" aria-label="Số điểm hiệu chỉnh">
            <Button
              variant="ghost"
              role="option"
              value="5"
              aria-selected="false"
            >
              5 điểm
            </Button>
            <Button
              variant="ghost"
              role="option"
              value="9"
              aria-selected="true"
            >
              9 điểm
            </Button>
          </div>
          <div id="diagram" role="img" aria-label="Sơ đồ hiệu chỉnh"></div>
        </div>
      </div>
      <div className="row">
        <p id="state">Chưa hiệu chỉnh</p>
        <Button variant="ghost" id="redo" hidden>
          Hiệu chỉnh lại
        </Button>
      </div>
      <label htmlFor="duration">
        <Timer />
        Thời gian quan sát
      </label>
      <div className="durationField">
        <Input
          id="duration"
          type="text"
          inputMode="decimal"
          defaultValue="0"
          autoComplete="off"
          aria-describedby="durationUnit durationHint"
        />
        <span id="durationUnit" className="unlimited">
          = Vô hạn
        </span>
      </div>
      <p id="durationHint" aria-live="polite" hidden></p>
      <label className="live-toggle">
        <input type="checkbox" defaultChecked role="switch" id="live" />
        Hiện vùng nhìn trực tiếp
      </label>
      <Button size="lg" className="primary" id="go" aria-live="polite">
        <span className="goLabel" id="loadLabel"><Download />Nạp model</span>
        <span className="goLabel" id="cameraLabel" hidden><Video />Bật webcam</span>
        <span className="goLabel" id="fullscreenLabel" hidden><Maximize />Bắt đầu toàn màn hình</span>
        <span className="goProgress">
          <span className="modelIcon" aria-hidden="true">
            <Spinner strokeWidth={2.5} />
            <svg className="modelCheck" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round">
              <circle cx="12" cy="12" r="10" />
              <path d="m7.5 12 3 3 6-6" pathLength="100" />
            </svg>
          </span>
          <span id="goMessage" />
        </span>
      </Button>
    </Card>
  )
}
