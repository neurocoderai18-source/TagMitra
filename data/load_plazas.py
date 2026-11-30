"""
Ghost Toll — Load toll plazas into DynamoDB
Run once after creating the GhostTollPlazas table.

Usage:
    pip install boto3
    python load_plazas.py

Prerequisites:
    - AWS CLI configured (aws configure) with your credentials
    - DynamoDB table 'GhostTollPlazas' created with:
        Partition key: plazaId (String)
    - Region: ap-south-1
"""

import json
import os
import boto3
from decimal import Decimal

REGION = "ap-south-1"
TABLE_NAME = "GhostTollPlazas"

def load():
    # Load JSON data
    data_path = os.path.join(os.path.dirname(__file__), "toll_plazas.json")
    with open(data_path, encoding="utf-8") as f:
        plazas = json.load(f, parse_float=Decimal)

    # Connect to DynamoDB
    dynamodb = boto3.resource("dynamodb", region_name=REGION)
    table = dynamodb.Table(TABLE_NAME)

    # Batch write (25 items max per batch)
    with table.batch_writer() as batch:
        for plaza in plazas:
            item = {
                "plazaId": plaza["plazaId"],
                "name": plaza["name"],
                "state": plaza["state"],
                "highway": plaza["highway"],
                "lat": Decimal(str(plaza["lat"])),
                "lon": Decimal(str(plaza["lon"])),
                "rate_car": Decimal(str(plaza["rates"]["car"])),
                "rate_lcv": Decimal(str(plaza["rates"]["lcv"])),
                "rate_bus_truck": Decimal(str(plaza["rates"]["bus_truck"])),
                "rate_multi_axle": Decimal(str(plaza["rates"]["multi_axle"])),
            }
            batch.put_item(Item=item)
            print(f"  ✅ {plaza['plazaId']} — {plaza['name']}")

    print(f"\n🎉 Done! Loaded {len(plazas)} toll plazas into {TABLE_NAME}")

if __name__ == "__main__":
    load()
