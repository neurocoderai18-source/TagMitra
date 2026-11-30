"""Quick local test: run the analyze Lambda handler with sample data."""
import sys, os, json

# Add the lambda directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "lambda", "analyze"))

# Monkey-patch boto3 to avoid needing AWS credentials
import types
class FakeDynamoDB:
    def Table(self, name): raise Exception("No DynamoDB locally")
class FakeBoto3:
    def resource(self, *a, **kw): return FakeDynamoDB()
import lambda_function
lambda_function.boto3 = types.SimpleNamespace(resource=lambda *a, **kw: FakeDynamoDB())

# Reset cached plazas so it re-loads from JSON fallback
lambda_function.TOLL_PLAZAS = None

# Load sample transactions
with open(os.path.join(os.path.dirname(__file__), "data", "sample_transactions.json")) as f:
    transactions = json.load(f)

# Build the event
event = {
    "httpMethod": "POST",
    "body": json.dumps({"transactions": transactions, "vehicleClass": "car"})
}

# Run
result = lambda_function.lambda_handler(event, None)
body = json.loads(result["body"])

print(f"Status: {result['statusCode']}")
print(f"Total transactions: {body['summary']['total_transactions']}")
print(f"Matched transactions: {body['summary']['matched_transactions']}")
print(f"Unmatched plazas: {body['summary']['unmatched_plazas']}")
print(f"Total anomalies: {body['summary']['total_anomalies']}")
print(f"Anomalies by type: {json.dumps(body['summary']['anomalies_by_type'], indent=2)}")
print(f"Total ghost amount: ₹{body['summary']['total_ghost_amount']}")
print()

for i, a in enumerate(body["anomalies"]):
    print(f"[{i+1}] {a['type']} — {a.get('severity', 'N/A')}")
    print(f"    {a['explanation'][:120]}...")
    print(f"    Ghost: ₹{a['ghost_amount']}")
    print()
