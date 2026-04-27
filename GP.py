import cv2
import numpy as np
from picamera2 import Picamera2
import time
import smtplib
import os
import getpass
from email.message import EmailMessage

# ---------- Helper functions ----------
def order_points(pts):
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect

def four_point_transform(image, pts):
    rect = order_points(pts)
    (tl, tr, br, bl) = rect
    widthA = np.sqrt(((br[0] - bl[0]) ** 2) + ((br[1] - bl[1]) ** 2))
    widthB = np.sqrt(((tr[0] - tl[0]) ** 2) + ((tr[1] - tl[1]) ** 2))
    maxWidth = max(int(widthA), int(widthB))
    heightA = np.sqrt(((tr[0] - br[0]) ** 2) + ((tr[1] - br[1]) ** 2))
    heightB = np.sqrt(((tl[0] - bl[0]) ** 2) + ((tl[1] - bl[1]) ** 2))
    maxHeight = max(int(heightA), int(heightB))
    dst = np.array([
        [0, 0],
        [maxWidth - 1, 0],
        [maxWidth - 1, maxHeight - 1],
        [0, maxHeight - 1]], dtype="float32")
    M = cv2.getPerspectiveTransform(rect, dst)
    warped = cv2.warpPerspective(image, M, (maxWidth, maxHeight))
    return warped

def find_document_contour(frame, resize_height=320):
    """Find quadrilateral document contour in frame (returns ordered corners in original scale)"""
    h, w = frame.shape[:2]
    ratio = h / resize_height
    small = cv2.resize(frame, (int(w/ratio), resize_height))
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5,5), 0)
    edged = cv2.Canny(blurred, 75, 200)
    contours, _ = cv2.findContours(edged, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    contours = sorted(contours, key=cv2.contourArea, reverse=True)
    for c in contours:
        peri = cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, 0.02 * peri, True)
        if len(approx) == 4:
            # Scale back to original frame size
            pts = approx.reshape(4,2) * (w / (w/ratio))
            return order_points(pts.astype(np.float32))
    return None

def extract_document_from_image(input_image, output_path=None):
    """Detect a document in `input_image`, extract (perspective transform) and save it.

    input_image may be a file path (str) or an OpenCV BGR numpy array.
    Returns the saved output path on success, or None if no document was found.
    """
    # Load if path provided
    if isinstance(input_image, str):
        image = cv2.imread(input_image)
        if image is None:
            raise FileNotFoundError(f"Could not read image: {input_image}")
    else:
        image = input_image.copy()

    corners = find_document_contour(image)
    if corners is None:
        return None

    extracted = four_point_transform(image, corners)

    if output_path is None:
        output_path = f"extracted_{int(time.time())}.jpg"

    cv2.imwrite(output_path, extracted)
    return output_path

def rotate_if_landscape(image, output_path=None):
    """
    If image is landscape (width > height) rotate 90° clockwise to make portrait.
    Returns the rotated BGR numpy array, or saves and returns the path if output_path given.
    """
    img = image.copy()
    h, w = img.shape[:2]
    if w > h:
        out = cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    else:
        out = img
    if output_path:
        cv2.imwrite(output_path, out)
        return output_path
    return out

def save_image_to_file(image, output_pdf_path):
    """
    Save an image to a single-page PDF.
    - image: OpenCV BGR numpy array or str path to an image file
    - output_pdf_path: target .pdf path (will overwrite if exists)
    Returns: output_pdf_path
    """
    from PIL import Image

    if isinstance(image, str):
        img = cv2.imread(image)
        if img is None:
            raise FileNotFoundError(f"Could not read image: {image}")
    else:
        img = image.copy()

    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(rgb)

    pil_img.save(output_pdf_path, "PDF", resolution=100.0)
    return output_pdf_path

def sharpen_image(img, amount=0.7, sigma=1.5):
    # Unsharp mask: sharpened = img*(1+amount) + blurred*(-amount)
    blurred = cv2.GaussianBlur(img, (0, 0), sigmaX=sigma)
    sharpened = cv2.addWeighted(img, 1.0 + amount, blurred, -amount, 0)
    return sharpened

def send_email_with_attachment(file_path, recipient_email,
                               sender_email="sjasminder94@gmail.com", sender_password="fsrptapvwnnlaups",
                               smtp_server="smtp.gmail.com", smtp_port=465):
    msg = EmailMessage()
    msg["Subject"] = "Scanned Document"
    msg["From"] = sender_email
    msg["To"] = recipient_email
    msg.set_content("Please find the scanned document attached.")

    with open(file_path, "rb") as f:
        data = f.read()
        name = os.path.basename(file_path)

    msg.add_attachment(data, maintype="application", subtype="pdf", filename=name)

    with smtplib.SMTP_SSL(smtp_server, smtp_port) as smtp:
        smtp.login(sender_email, sender_password)
        smtp.send_message(msg)

    try:
        base, ext = os.path.splitext(file_path)
        ext = ext.lower()

        if os.path.exists(file_path):
            os.remove(file_path)

        image_exts = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp")
        pdf_exts = (".pdf",)

        if ext in pdf_exts:
            for ie in image_exts:
                img_path = base + ie
                if os.path.exists(img_path):
                    os.remove(img_path)
        elif ext in image_exts:
            pdf_path = base + ".pdf"
            if os.path.exists(pdf_path):
                os.remove(pdf_path)
    except Exception:
        pass

# ---------- Main scanner with live window ----------
def scan_document_live():
    picam2 = Picamera2()
    config = picam2.create_preview_configuration(main={"size": (3280, 2464)})
    picam2.configure(config)
    picam2.start()
    time.sleep(2)

    print("Live Document Scanner with Window")
    print("Hold a document in front of the camera.")
    print("When detected and stable for 2 seconds, it will auto-capture and extract.")
    print("Press 'q' to quit.")

    cv2.namedWindow("Scanner", cv2.WINDOW_NORMAL)

    prev_corners = None
    stable_counter = 0
    REQUIRED_STABLE = 4      # frames
    MOVEMENT_THRESHOLD = 25 # pixels
    captured = False

    while True:
        frame = picam2.capture_array()
        frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
        display = frame.copy()

        corners = find_document_contour(frame)

        if corners is not None:
            cv2.drawContours(display, [corners.astype(int)], -1, (0, 255, 0), 2)
            cv2.putText(display, "Document Detected", (10,30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0,255,0), 2)

            if prev_corners is not None:
                movement = np.max(np.linalg.norm(corners - prev_corners, axis=1))
                if movement < MOVEMENT_THRESHOLD:
                    stable_counter += 1
                else:
                    stable_counter = 0
            else:
                stable_counter = 0

            prev_corners = corners.copy()

            cv2.putText(display, f"Stable: {stable_counter}/{REQUIRED_STABLE}", (10,60),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,0), 1)

            if stable_counter >= REQUIRED_STABLE:
                print("Document stable. Capturing high-res scan...")
                picam2.stop()
                high_res_config = picam2.create_still_configuration(main={"size": (3280,2464)})
                picam2.configure(high_res_config)
                picam2.start()
                time.sleep(1)
                high_res = picam2.capture_array()
                high_res = cv2.cvtColor(high_res, cv2.COLOR_RGB2BGR)
                picam2.stop()

                # Scale corners to high-res
                h, w = frame.shape[:2]
                hh, ww = high_res.shape[:2]
                scale_x = ww / w
                scale_y = hh / h
                scaled_corners = corners * [scale_x, scale_y]

                timestamp = int(time.time())
                out_name = f"extracted_{timestamp}.png"
                saved = extract_document_from_image(high_res, out_name)
                if saved:
                    straightened = rotate_if_landscape(cv2.imread(saved))
                    sharpened = sharpen_image(straightened, amount=0.7, sigma=1.5)
                    cv2.imwrite(saved, sharpened)
                    pdf_path = saved.rsplit('.', 1)[0] + '.pdf'
                    save_image_to_file(sharpened, pdf_path)
                else:
                    # fallback transform using scaled_corners
                    extracted = four_point_transform(high_res, scaled_corners)
                    cv2.imwrite(out_name, extracted)
                    saved = out_name
                    straightened = rotate_if_landscape(cv2.imread(saved))
                    sharpened = sharpen_image(straightened, amount=0.7, sigma=1.5)
                    pdf_path = saved.rsplit('.', 1)[0] + '.pdf'
                    save_image_to_file(sharpened, pdf_path)

                cv2.namedWindow("Preview")
                print("Accept scan? (y = accept / n = rescan / q = quit) ", end="", flush=True)
                # Show preview and ask user to confirm
                while True:
                    preview = straightened.copy()
                    cv2.imshow("Preview", preview)
                    key = cv2.waitKey(0) & 0xFF
                    if key == ord('y'):
                        choice = "y"
                        print("y")
                        break
                    elif key == ord('n'):
                        choice = "n"
                        print("n")
                        break
                    elif key == ord('q'):
                        choice = "q"
                        print("q")
                        break
                cv2.destroyWindow("Preview")
                if choice == "y":
                    recipient = input("Recipient email (leave blank to skip): ").strip()
                    if recipient:
                        try:
                            send_email_with_attachment(pdf_path, recipient)
                            print("Email sent successfully.")
                        except Exception as e:
                            print(f"Failed to send email: {e}")
                    captured = True
                    break
                elif choice == "q":
                    print("Quit by user.")
                    break
                else:  # rescan: remove temp files and restart preview mode
                    try:
                        if os.path.exists(saved):
                            os.remove(saved)
                        if os.path.exists(pdf_path):
                            os.remove(pdf_path)
                    except Exception:
                        pass
                    # Restore preview configuration and continue scanning
                    picam2.configure(config)
                    picam2.start()
                    time.sleep(1)
                    prev_corners = None
                    stable_counter = 0
                    continue
        else:
            prev_corners = None
            stable_counter = 0
            cv2.putText(display, "No document detected", (10,30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0,0,255), 2)

        cv2.imshow("Scanner", display)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            print("Quit by user.")
            break

    cv2.destroyAllWindows()
    try:
        picam2.stop()
    except Exception:
        pass
    print("Scanner finished.")

if __name__ == "__main__":
    scan_document_live()