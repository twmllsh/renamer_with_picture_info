import os
import glob
import hashlib
import re
import threading
import queue
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
from PIL import Image
from PIL.ExifTags import TAGS, GPSTAGS
from geopy.geocoders import Nominatim

def get_decimal_from_dms(dms, ref):
    if not dms:
        return 0.0
    try:
        degrees = float(dms[0])
        minutes = float(dms[1])
        seconds = float(dms[2])
    except (TypeError, IndexError, ValueError):
        try:
            degrees = float(dms)
            minutes, seconds = 0.0, 0.0
        except:
            return 0.0
        
    decimal = degrees + minutes / 60.0 + seconds / 3600.0
    if ref in ['S', 'W']:
        decimal = -decimal
    return decimal

def get_photo_meta(image_path):
    """사진에서 위도, 경도, 촬영 날짜를 추출합니다."""
    lat, lon, date_str = None, None, None
    try:
        with Image.open(image_path) as image:
            exif = image._getexif()
            if not exif:
                return None, None, None
            
            exif_data = {}
            for k, v in exif.items():
                tag = TAGS.get(k)
                if tag == 'GPSInfo':
                    decoded_gps = {}
                    for gk, gv in v.items():
                        decoded_gps[GPSTAGS.get(gk, gk)] = gv
                    exif_data['GPSInfo'] = decoded_gps
                elif tag == 'DateTimeOriginal':
                    exif_data['DateTimeOriginal'] = v
            
            # GPS 추출
            if 'GPSInfo' in exif_data:
                gps_info = exif_data['GPSInfo']
                lat = get_decimal_from_dms(gps_info.get('GPSLatitude'), gps_info.get('GPSLatitudeRef'))
                lon = get_decimal_from_dms(gps_info.get('GPSLongitude'), gps_info.get('GPSLongitudeRef'))
            
            # 날짜 추출 (YYYY:MM:DD HH:MM:SS -> YYYYMMDD)
            if 'DateTimeOriginal' in exif_data:
                raw_date = exif_data['DateTimeOriginal']
                date_str = raw_date.split()[0].replace(':', '')
                
    except Exception as e:
        raise RuntimeError(f"파일 읽기 오류: {e}")
    return lat, lon, date_str

def compute_file_hash(file_path, chunk_size=65536):
    """파일 내용을 기준으로 MD5 해시를 계산합니다 (완전 동일 파일 판별용)."""
    hasher = hashlib.md5()
    with open(file_path, 'rb') as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()

LOT_NUMBER_PATTERN = re.compile(r'\s*(?:산\s*)?\d+(?:-\d+)?번지\s*')

def strip_lot_number(name):
    """지번(예: '388번지', '산12-3번지') 부분을 제거하고 동/리 이름만 남깁니다."""
    cleaned = LOT_NUMBER_PATTERN.sub(' ', name).strip()
    return cleaned if cleaned else name

def extract_dong_or_ri(address_details):
    for key in ['suburb', 'village', 'town', 'neighborhood', 'city_district']:
        if key in address_details:
            return strip_lot_number(address_details[key])
    return "알수없는지역"

class PhotoRenamerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("사진 자동 정리기 (Photo Renamer)")
        self.root.geometry("700x600")
        self.root.minsize(600, 500)
        
        # Windows 고해상도(DPI) 대응
        try:
            from ctypes import windll
            windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
            
        self.target_dir = tk.StringVar(value=os.getcwd())
        self.sort_mode = tk.StringVar(value="date")
        self.queue = queue.Queue()
        self.is_running = False
        
        self.setup_styles()
        self.setup_ui()
        self.check_queue()
        
    def setup_styles(self):
        style = ttk.Style()
        style.theme_use('clam')
        
        bg_color = "#f8f9fa"
        primary_color = "#4a90e2"
        secondary_color = "#e6f0fa"
        text_color = "#333333"
        
        # 전반적인 컨트롤 배경 및 폰트
        style.configure(".", background=bg_color, foreground=text_color, font=("Malgun Gothic", 10))
        style.configure("TFrame", background=bg_color)
        
        # 그룹 박스 (Labelframe) 스타일
        style.configure("TLabelframe", background=bg_color, borderwidth=1, relief="solid")
        style.configure("TLabelframe.Label", background=bg_color, font=("Malgun Gothic", 10, "bold"), foreground=primary_color)
        
        # 버튼 스타일
        style.configure("TButton", font=("Malgun Gothic", 10, "bold"), borderwidth=1, focuscolor="none")
        style.map("TButton",
                  background=[("active", primary_color), ("!disabled", secondary_color)],
                  foreground=[("active", "#ffffff"), ("!disabled", primary_color)])
                  
        # 강조용 동작 버튼 스타일
        style.configure("Action.TButton", font=("Malgun Gothic", 11, "bold"), background=primary_color, foreground="#ffffff")
        style.map("Action.TButton",
                  background=[("active", "#357abd"), ("!disabled", primary_color)],
                  foreground=[("active", "#ffffff"), ("!disabled", "#ffffff")])
                  
        # 진행 바 스타일
        style.configure("TProgressbar", thickness=18, troughcolor="#e9ecef", background=primary_color)

    def setup_ui(self):
        # 메인 패딩 프레임
        main_frame = ttk.Frame(self.root, padding="15")
        main_frame.pack(fill=tk.BOTH, expand=True)
        
        # 1. 상단 타이틀 영역
        title_lbl = ttk.Label(main_frame, text="📸 사진 자동 위치/날짜별 정리기", font=("Malgun Gothic", 16, "bold"), foreground="#2c3e50")
        title_lbl.pack(pady=(0, 15), anchor="w")
        
        # 2. 폴더 선택 영역
        dir_frame = ttk.LabelFrame(main_frame, text=" 대상 폴더 선택 ", padding="10")
        dir_frame.pack(fill=tk.X, pady=(0, 15))
        
        self.entry_dir = ttk.Entry(dir_frame, textvariable=self.target_dir, font=("Malgun Gothic", 10))
        self.entry_dir.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        
        self.btn_browse = ttk.Button(dir_frame, text="폴더 열기", command=self.browse_folder)
        self.btn_browse.pack(side=tk.RIGHT)

        # 2-1. 정리 기준 선택 영역
        mode_frame = ttk.LabelFrame(main_frame, text=" 정리 기준 ", padding="10")
        mode_frame.pack(fill=tk.X, pady=(0, 15))

        self.radio_date = ttk.Radiobutton(mode_frame, text="촬영 날짜별로 폴더 생성 (기본)", variable=self.sort_mode, value="date")
        self.radio_date.pack(side=tk.LEFT, padx=(0, 20))

        self.radio_region = ttk.Radiobutton(mode_frame, text="촬영 지역별로 폴더 생성", variable=self.sort_mode, value="region")
        self.radio_region.pack(side=tk.LEFT)

        # 3. 진행도 및 동작 버튼 영역
        control_frame = ttk.Frame(main_frame)
        control_frame.pack(fill=tk.X, pady=(0, 10))
        
        self.btn_start = ttk.Button(control_frame, text="정리 시작", style="Action.TButton", command=self.start_processing)
        self.btn_start.pack(side=tk.LEFT, ipadx=15, ipady=3)
        
        self.status_lbl = ttk.Label(control_frame, text="대기 중...", font=("Malgun Gothic", 10, "italic"), foreground="#7f8c8d")
        self.status_lbl.pack(side=tk.RIGHT, pady=5)
        
        # 진행 상태 바
        self.progress = ttk.Progressbar(main_frame, mode="determinate")
        self.progress.pack(fill=tk.X, pady=(0, 15))
        
        # 4. 작업 로그 영역
        log_frame = ttk.LabelFrame(main_frame, text=" 작업 로그 ", padding="10")
        log_frame.pack(fill=tk.BOTH, expand=True)
        
        self.log_text = ScrolledText(log_frame, wrap=tk.WORD, font=("Consolas", 9), bg="#ffffff", fg="#2c3e50", borderwidth=1, relief="solid")
        self.log_text.pack(fill=tk.BOTH, expand=True)
        
        # 초기 메시지 추가
        self.append_log("프로그램이 시작되었습니다. 정리할 사진 폴더를 선택한 뒤 [정리 시작] 버튼을 클릭하세요.\n")
        self.append_log("지원 확장자: JPG, JPEG, PNG\n")

    def browse_folder(self):
        selected = filedialog.askdirectory(initialdir=self.target_dir.get(), title="사진 정리 대상 폴더 선택")
        if selected:
            selected = os.path.abspath(selected)
            self.target_dir.set(selected)
            self.append_log(f"대상 폴더 변경됨: {selected}\n")

    def append_log(self, text):
        self.log_text.insert(tk.END, text)
        self.log_text.see(tk.END)

    def start_processing(self):
        if self.is_running:
            return
            
        path = self.target_dir.get()
        if not path or not os.path.isdir(path):
            messagebox.showerror("오류", "선택된 폴더가 유효하지 않습니다.")
            return
            
        sort_mode = self.sort_mode.get()

        self.is_running = True
        self.btn_start.config(state="disabled")
        self.btn_browse.config(state="disabled")
        self.entry_dir.config(state="disabled")
        self.radio_date.config(state="disabled")
        self.radio_region.config(state="disabled")
        self.progress['value'] = 0
        self.log_text.delete("1.0", tk.END)

        # 백그라운드 스레드에서 정리 로직 작동
        threading.Thread(target=self.worker_thread, args=(path, sort_mode), daemon=True).start()

    def worker_thread(self, target_dir, sort_mode):
        self.queue.put(("status", "사진 검색 중..."))
        self.queue.put(("log", f"작업 폴더: {target_dir}\n"))
        
        geolocator = Nominatim(user_agent="geo_photo_folder_renamer_v2")
        
        # 대소문자 구분 없는 파일 시스템(macOS, Windows)에서는 '*.jpg'와 '*.JPG'가
        # 동일한 파일을 중복으로 찾아내므로, 정규화된 경로 기준으로 중복을 제거한다.
        extensions = ('*.jpg', '*.jpeg', '*.png', '*.JPG', '*.JPEG', '*.PNG')
        photo_files = []
        seen_paths = set()
        for ext in extensions:
            for path in glob.glob(os.path.join(target_dir, ext)):
                normalized = os.path.normcase(os.path.abspath(path))
                if normalized not in seen_paths:
                    seen_paths.add(normalized)
                    photo_files.append(path)
            
        if not photo_files:
            self.queue.put(("log", "\n[안내] 처리할 사진 파일(*.jpg, *.jpeg, *.png)이 존재하지 않습니다.\n"))
            self.queue.put(("finished", (0, 0, 0)))
            return

        # 중복 파일 검사 (파일 내용 완전 일치 기준) 및 '중복' 폴더로 이동
        self.queue.put(("status", "중복 사진 검사 중..."))
        self.queue.put(("log", f"\n[중복 검사] {len(photo_files)}개 파일의 내용을 비교합니다...\n"))

        hash_to_path = {}
        unique_files = []
        duplicate_count = 0

        for file_path in photo_files:
            old_name = os.path.basename(file_path)
            try:
                file_hash = compute_file_hash(file_path)
            except Exception as e:
                self.queue.put(("log", f"[경고] {old_name}: 해시 계산 실패 ({e})\n"))
                unique_files.append(file_path)
                continue

            if file_hash not in hash_to_path:
                hash_to_path[file_hash] = file_path
                unique_files.append(file_path)
                continue

            original_name = os.path.basename(hash_to_path[file_hash])
            dup_folder = os.path.join(target_dir, "중복")
            os.makedirs(dup_folder, exist_ok=True)

            base_name, base_ext = os.path.splitext(old_name)
            dup_path = os.path.join(dup_folder, old_name)
            count = 1
            while os.path.exists(dup_path):
                dup_path = os.path.join(dup_folder, f"{base_name}_{count}{base_ext}")
                count += 1

            try:
                os.rename(file_path, dup_path)
                self.queue.put(("log", f"[중복] {old_name} -> {original_name}와(과) 동일. '중복' 폴더로 이동\n"))
                duplicate_count += 1
            except Exception as e:
                self.queue.put(("log", f"[경고] {old_name}: 중복 파일 이동 실패 ({e})\n"))
                unique_files.append(file_path)

        if duplicate_count:
            self.queue.put(("log", f"[중복 검사 완료] {duplicate_count}개의 중복 파일을 '중복' 폴더로 이동했습니다.\n\n"))
        else:
            self.queue.put(("log", "[중복 검사 완료] 중복 파일이 없습니다.\n\n"))

        photo_files = unique_files

        if not photo_files:
            self.queue.put(("log", "[안내] 중복 제거 후 정리할 사진 파일이 남아있지 않습니다.\n"))
            self.queue.put(("finished", (0, 0, duplicate_count)))
            return

        total_files = len(photo_files)
        self.queue.put(("progress_max", total_files))
        self.queue.put(("log", f"총 {total_files}개의 사진 파일을 발견했습니다. 정리를 시작합니다.\n\n"))
        
        success_count = 0
        fail_count = 0
        
        for index, file_path in enumerate(photo_files):
            dir_name, old_name = os.path.split(file_path)
            base_name, base_ext = os.path.splitext(old_name)
            
            self.queue.put(("status", f"처리 중 ({index+1}/{total_files}): {old_name}"))
            
            try:
                lat, lon, date_str = get_photo_meta(file_path)
                
                # 1. 날짜가 없으면 '날짜미상' 처리
                if not date_str:
                    date_str = "날짜미상"
                    
                # 2. GPS가 없으면 '위치미상' 처리
                if not lat or not lon:
                    self.queue.put(("log", f"[분류] {old_name} -> GPS 정보 없음 (위치미상)\n"))
                    addr_name = "위치미상"
                else:
                    try:
                        location = geolocator.reverse((lat, lon), language='ko', addressdetails=True)
                        time.sleep(1) # API 과부하 방지
                        
                        if location and 'address' in location.raw:
                            addr_name = extract_dong_or_ri(location.raw['address'])
                        else:
                            addr_name = "위치미상"
                    except Exception as e:
                        self.queue.put(("log", f"[경고] {old_name}: 주소 변환 실패 ({e})\n"))
                        addr_name = "변환오류"

                # 파일명 금지 문자 정제
                addr_name = addr_name.replace(" ", "_").replace("/", "_").replace("\\", "_")

                # 3. 정리 기준에 따라 폴더명 및 파일명 베이스 결정
                if sort_mode == "region":
                    folder_name = addr_name
                    file_base = base_name  # 원본 파일명 유지
                else:  # "date" (기본)
                    folder_name = date_str
                    file_base = f"{addr_name}_{date_str}"

                output_folder = os.path.join(dir_name, folder_name)

                # 폴더가 없으면 생성
                if not os.path.exists(output_folder):
                    os.makedirs(output_folder)

                # 4. 새 파일명 결정 및 중복 처리 (숫자 붙이기)
                count = 1
                new_name = f"{file_base}{base_ext}"
                new_path = os.path.join(output_folder, new_name)

                while os.path.exists(new_path):
                    new_name = f"{file_base}_{count}{base_ext}"
                    new_path = os.path.join(output_folder, new_name)
                    count += 1
                    
                os.rename(file_path, new_path)
                self.queue.put(("log", f"[성공] {old_name} -> [{folder_name}] {new_name}\n"))
                success_count += 1
                
            except Exception as e:
                self.queue.put(("log", f"[실패] {old_name} 처리 실패: {e}\n"))
                fail_count += 1
                
            self.queue.put(("progress_val", index + 1))
            
        self.queue.put(("finished", (success_count, fail_count, duplicate_count)))

    def on_process_finished(self, results):
        success_count, fail_count, duplicate_count = results
        self.is_running = False
        self.btn_start.config(state="normal")
        self.btn_browse.config(state="normal")
        self.entry_dir.config(state="normal")
        self.radio_date.config(state="normal")
        self.radio_region.config(state="normal")
        self.status_lbl.config(text="작업 완료")

        msg = f"정리 작업이 완료되었습니다!\n\n중복 제거: {duplicate_count}건\n성공: {success_count}건\n실패: {fail_count}건"
        self.append_log(f"\n========================================\n{msg}\n")
        messagebox.showinfo("완료", msg)

    def check_queue(self):
        try:
            while True:
                msg_type, data = self.queue.get_nowait()
                if msg_type == "log":
                    self.append_log(data)
                elif msg_type == "progress_max":
                    self.progress['maximum'] = data
                    self.progress['value'] = 0
                elif msg_type == "progress_val":
                    self.progress['value'] = data
                elif msg_type == "status":
                    self.status_lbl.config(text=data)
                elif msg_type == "finished":
                    self.on_process_finished(data)
                self.queue.task_done()
        except queue.Empty:
            pass
        self.root.after(100, self.check_queue)

def main():
    root = tk.Tk()
    app = PhotoRenamerApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()
