import sys
import httpx

HEALTH_CHECK_URL = "http://localhost:8787/api/health"

def main():
    print(f"Verifying Iteration 0 backend health at {HEALTH_CHECK_URL}...")
    try:
        response = httpx.get(HEALTH_CHECK_URL, timeout=10.0)
    except Exception as exc:
        print(f"FAIL: Unable to connect to Worker dev server at {HEALTH_CHECK_URL}. Error: {exc}")
        sys.exit(1)

    if response.status_code != 200:
        print(f"FAIL: Expected HTTP status 200, got {response.status_code}. Response body: {response.text}")
        sys.exit(1)

    data = response.json()
    print(f"Received response: {data}")

    if data.get("status") != "healthy":
        print(f"FAIL: Expected status to be 'healthy', got '{data.get('status')}'")
        sys.exit(1)

    if data.get("worker") != "online":
        print(f"FAIL: Expected worker to be 'online', got '{data.get('worker')}'")
        sys.exit(1)

    if data.get("database") != "connected":
        print(f"FAIL: Expected database to be 'connected', got '{data.get('database')}'")
        sys.exit(1)

    print("SUCCESS: Iteration 0 verification passed! Backend and Supabase database are connected.")

if __name__ == "__main__":
    main()
