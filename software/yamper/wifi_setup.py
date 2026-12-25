import time
from . import config
from . import wifi
from . import wifi_portal

def run_setup_mode(eyes, should_continue=lambda: True):
    """Serve the setup hotspot until connected; return False if asked to stop.

    The hotspot closes every WIFI_SETUP_TIMEOUT seconds to retry saved networks,
    so Yamper recovers by itself when the router was only slow to come back.
    """
    print("entering wifi setup mode...")
    
    error_msg = None
    
    while should_continue():
        eyes.set_state("wifi_setup")
        wifi.set_setup_status("scanning...")
        print("scanning for networks...")
        networks = wifi.scan_networks()

        # 2. Start Hotspot
        wifi.set_setup_status("hotspot starting")
        if not wifi.start_hotspot():
            print("Failed to start hotspot! Retrying in 10s...")
            time.sleep(10)
            continue
            
        wifi.set_setup_status("portal ready")
        print(f"Hotspot started. Connect to '{config.WIFI_SETUP_AP_SSID}'.")
        
        # 3. Run Portal
        ssid = None
        password = None
        deadline = time.monotonic() + config.WIFI_SETUP_TIMEOUT
        try:
            # Blocks until credentials are submitted
            ssid, password = wifi_portal.run_portal(
                config.WIFI_SETUP_PORT,
                error_msg=error_msg,
                networks=networks,
                should_continue=lambda: should_continue() and time.monotonic() < deadline,
            )
        except Exception:
            # Password safety: never print raw exceptions that could contain passwords
            print("Portal encountered an error.")
            
        # 4. Stop Hotspot before trying to connect
        wifi.set_setup_status("connecting")
        print("stopping hotspot...")
        wifi.stop_hotspot()
        
        # Give wireless interface a moment to settle
        time.sleep(2)
        
        if not ssid:
            if not should_continue():
                break
            wifi.set_setup_status("reconnecting")
            eyes.set_state("wifi_error")
            if wifi.wait_for_internet(config.WIFI_CONNECT_TIMEOUT, should_continue):
                print("Saved network is back.")
                return True
            error_msg = None
            continue

        # 5. Connect to chosen WiFi
        print(f"Connecting to SSID '{ssid}'...")
        success = wifi.connect_to_wifi(ssid, password)

        if success:
            wifi.set_setup_status("success")
            print("Connected successfully!")
            return True
        else:
            wifi.set_setup_status("failed")
            eyes.set_state("wifi_error")
            print("Connection failed.")
            error_msg = "Failed to connect. Please check password and try again."
            # Wait a few seconds before restarting the hotspot
            time.sleep(3)

    return False
