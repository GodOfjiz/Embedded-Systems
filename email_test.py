import smtplib
import os
from email.message import EmailMessage

def send_email_with_attachment():
    # --- 1. Configuration ---
    smtp_server = "smtp.gmail.com"  # Change for Outlook/Yahoo
    smtp_port = 465                 # For SSL
    sender_email = "sjasminder94@gmail.com"
    sender_password = "fsrptapvwnnlaups"  # Use an App Password, not your real password
    recipient_email = "sjasminder94@gmail.com"
    
    subject = "Document for your review"
    body = "Hello, please find the requested file attached to this email."
    file_path = "Group_Project.pdf"  # The path to your file

    # --- 2. Create the Email Message ---
    msg = EmailMessage()
    msg['Subject'] = subject
    msg['From'] = sender_email
    msg['To'] = recipient_email
    msg.set_content(body)

    # --- 3. Process the Attachment ---
    if os.path.exists(file_path):
        with open(file_path, 'rb') as f:
            file_data = f.read()
            file_name = os.path.basename(file_path)
            
        msg.add_attachment(
            file_data,
            maintype='application',
            subtype='octet-stream',
            filename=file_name
        )
    else:
        print(f"Error: The file {file_path} was not found.")
        return

    # --- 4. Send the Email ---
    try:
        with smtplib.SMTP_SSL(smtp_server, smtp_port) as smtp:
            smtp.login(sender_email, sender_password)
            smtp.send_message(msg)
        print("Email sent successfully!")
    except Exception as e:
        print(f"Failed to send email: {e}")

if __name__ == "__main__":
    send_email_with_attachment()