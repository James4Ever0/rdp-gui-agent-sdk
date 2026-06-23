# example.py
import cv2
import time
from sdk.aardwolf_agent import AardwolfRDPClient

def main():
    # Connect to a remote Windows machine (adjust URL and credentials)
    client = AardwolfRDPClient(
        url="rdp+ntlm-password://DOMAIN\\username:password@192.168.1.100",
        width=1280,
        height=720,
        bpp=32,
        keyboard_layout="enus"
    )
    try:
        client.connect(timeout=15)
        print("Connected to remote desktop")

        # Show live screen using OpenCV
        cv2.namedWindow("Remote Desktop", cv2.WINDOW_NORMAL)
        while True:
            frame = client.get_screenshot()
            cv2.imshow("Remote Desktop", frame)
            key = cv2.waitKey(50) & 0xFF
            if key == ord('q'):
                break
            elif key == ord('c'):
                # Example: click at center of screen
                h, w = frame.shape[:2]
                client.mouse_click(w//2, h//2, button="left")
                print("Clicked center")
            elif key == ord('t'):
                client.type_string("Hello from agent!")
                print("Typed hello")
            elif key == ord('x'):
                # Execute a command (assuming cmd is open)
                client.execute_command("ipconfig")
                print("Executed ipconfig")
            elif key == ord('m'):
                # Move mouse to top-left
                client.mouse_move(100, 100)
                print("Mouse moved")

        cv2.destroyAllWindows()
    finally:
        client.disconnect()

if __name__ == "__main__":
    main()