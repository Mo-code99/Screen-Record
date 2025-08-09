import os
import datetime
import socket
import numpy as np
import cv2
import mss
import time
import shutil
import paramiko
import tempfile
import signal
import subprocess
from threading import Thread

device_name = socket.gethostname()
user_name = os.getlogin()

base_folder = "sym"
if not os.path.exists(base_folder):
    os.makedirs(base_folder)

print(f"البرنامج بدأ على الجهاز: {device_name} (المستخدم: {user_name})")

stop_recording = False
current_out = None  # لتخزين كائن VideoWriter الحالي
current_temp_path = None  # لتخزين المسار المؤقت للفيديو

def handle_exit(signum, frame):
    global stop_recording, current_out, current_temp_path
    print("تم استقبال إشارة الإغلاق، يتم إنهاء التسجيل بأمان.")
    stop_recording = True

    # إغلاق كائن VideoWriter إذا كان مفتوحًا
    if current_out is not None and current_out.isOpened():
        current_out.release()
        print("تم إغلاق الفيديو بأمان.")

    # إذا كان هناك ملف فيديو مؤقت، قم بنقله إلى الموقع النهائي
    if current_temp_path is not None and os.path.exists(current_temp_path):
        final_path = os.path.join(base_folder, "final_video_on_exit.mp4")
        shutil.move(current_temp_path, final_path)
        print(f"تم حفظ الفيديو النهائي في: {final_path}")
        current_temp_path = None  # إعادة تعيين المسار المؤقت

signal.signal(signal.SIGINT, handle_exit)
signal.signal(signal.SIGTERM, handle_exit)

def create_folder_structure():
    now = datetime.datetime.now()
    year = now.strftime("%Y")
    month = now.strftime("%m")
    day = now.strftime("%d")
    hour = now.strftime("%H")
    folder_path = os.path.join(base_folder, year, month, day, hour)
    if not os.path.exists(folder_path):
        os.makedirs(folder_path)
    return folder_path

def notify_sound(event):
    try:
        import winsound
        if event == "start":
            winsound.Beep(1000, 500)
        elif event == "end":
            winsound.Beep(500, 500)
    except:
        print("الصوت غير مدعوم على النظام الحالي.")

def check_disk_space():
    total, used, free = shutil.disk_usage(base_folder)
    free_gb = free // (2**30)
    print(f"المساحة المتبقية على القرص: {free_gb} جيجابايت.")
    if free_gb < 1:
        print("تحذير: المساحة المتبقية أقل من 1 جيجابايت. قد تواجه مشاكل أثناء التسجيل.")

def is_network_connected():
    try:
        socket.create_connection(("8.8.8.8", 53), timeout=2)
        return True
    except:
        return False

def repair_video(file_path):
    repaired_file = file_path.replace(".mp4", "_repaired.mp4")
    try:
        subprocess.run(["ffmpeg", "-i", file_path, "-c", "copy", repaired_file], check=True)
        print(f"تم إصلاح الملف: {repaired_file}")
        return repaired_file
    except subprocess.CalledProcessError as e:
        print(f"فشل إصلاح الملف: {e}")
        return None

def start_recording(monitor_index=1, frame_rate=30, resolution=None):
    global stop_recording, current_out, current_temp_path
    while not stop_recording:
        try:
            with mss.mss() as sct:
                monitors = sct.monitors
                if len(monitors) < 2:
                    print("لم يتم العثور على شاشة صالحة للتسجيل!")
                    return
                monitor = monitors[monitor_index]
                screen_size = resolution or (monitor["width"], monitor["height"])
                fourcc = cv2.VideoWriter_fourcc(*"mp4v")

                while not stop_recording:
                    folder_path = create_folder_structure()
                    timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                    video_filename = f"{device_name}_{user_name}_{timestamp}.mp4"

                    with tempfile.NamedTemporaryFile(delete=False, suffix=".mp4", dir=folder_path) as temp_file:
                        current_temp_path = temp_file.name  # تخزين المسار المؤقت
                    current_out = cv2.VideoWriter(current_temp_path, fourcc, frame_rate, screen_size)
                    print(f"بدأ التسجيل: {current_temp_path}")

                    start_time = time.time()
                    while time.time() - start_time <= 3600 and not stop_recording:
                        screenshot = sct.grab(monitor)
                        frame = np.array(screenshot)
                        frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)

                        if not is_network_connected():
                            cv2.putText(frame, "Network Disconnected", (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)

                        if current_out:
                            current_out.write(frame)

                    if current_out:
                        current_out.release()
                        current_out = None

                    final_path = os.path.join(folder_path, video_filename)
                    shutil.move(current_temp_path, final_path)
                    print(f"تم حفظ الفيديو: {final_path}")
                    notify_sound("end")
                    current_temp_path = None  # إعادة تعيين المسار المؤقت

        except Exception as e:
            print(f"حدث خطأ أثناء التسجيل: {e}")
            print("إعادة محاولة التسجيل بعد 5 ثوانٍ...")
            time.sleep(5)
        finally:
            if current_out is not None and current_out.isOpened():
                current_out.release()
            try:
                cv2.destroyAllWindows()
            except cv2.error:
                print("لم يتم تنفيذ cv2.destroyAllWindows بسبب عدم توفر الدعم للنوافذ الرسومية.")

def delete_old_files(days=30):
    now = time.time()
    print("حذف الملفات القديمة...")
    for root, dirs, files in os.walk(base_folder):
        for file in files:
            file_path = os.path.join(root, file)
            if os.stat(file_path).st_mtime < now - days * 86400:
                os.remove(file_path)
                print(f"تم حذف الملف: {file_path}")

def upload_to_server(file_path):
    host = "your.server.address"
    username = "username"
    password = "password"
    try:
        transport = paramiko.Transport((host, 22))
        transport.connect(username=username, password=password)
        sftp = paramiko.SFTPClient.from_transport(transport)
        
        remote_path = f"/remote/folder/{os.path.basename(file_path)}"
        sftp.put(file_path, remote_path)
        print(f"تم رفع الملف: {file_path} إلى {remote_path}")
        
        sftp.close()
        transport.close()
    except Exception as e:
        print(f"خطأ أثناء رفع الملف: {e}")

if __name__ == "__main__":
    delete_thread = Thread(target=delete_old_files, args=(30,))
    delete_thread.daemon = True
    delete_thread.start()
    monitor_index = 1
    frame_rate = 30
    start_recording(monitor_index=monitor_index, frame_rate=frame_rate)
