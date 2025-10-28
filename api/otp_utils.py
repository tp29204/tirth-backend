import random
from datetime import datetime, timedelta

# In-memory OTP store
OTP_STORE = {}

def generate_otp(mobileno):
    otp = random.randint(100000, 999999)
    expiry = datetime.now() + timedelta(minutes=5)  # OTP valid for 5 minutes

    # Save OTP with expiry
    OTP_STORE[mobileno] = {"otp": otp, "expires_at": expiry}
    
    # Print OTP and mobile number
    print(f"[Generated] Mobile: {mobileno}, OTP: {otp}, Expires at: {expiry}")
    
    return otp

def verify_otp(mobileno, input_otp):
    data = OTP_STORE.get(mobileno)
    
    # Print current OTP store
    print(f"[OTP Store] {OTP_STORE}")

    if not data:
        return False, "No OTP requested for this number"

    if datetime.now() > data["expires_at"]:
        return False, "OTP has expired"

    if str(data["otp"]) != str(input_otp):
        return False, "Invalid OTP"

    # OTP verified: remove it
    del OTP_STORE[mobileno]
    return True, "OTP verified successfully"