import csv
import io


def sample_row(resource, number):
    if resource == "customers":
        return {
            "Müşteri": f"M-{number:04}",
            "Şehir": ["İzmir", "Ankara", "Bursa", "Antalya"][number % 4],
            "Üyelik": "Plus" if number % 3 == 0 else "Standart"
        }
    return {
        "Sipariş": f"S-{number:04}",
        "Durum": ["Hazırlanıyor", "Kargoda", "Teslim edildi"][number % 3],
        "Tutar (TL)": (number * 147) % 3000 + 50
    }


def execute_tool(action: str, resource: str, context: dict) -> dict:
    """
    İzin verilen araçları kontrollü şekilde çalıştırır.
    """

    if resource in ("customers", "orders") and action in ("read", "export"):
        count = context.get("count", 1)
        if type(count) is not int or not 1 <= count <= 1000:
            raise ValueError("Invalid record count.")
        rows = [sample_row(resource, i) for i in range(1, count + 1)]
        result = {"count": count, "rows": rows}
        if action == "export":
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=rows[0], delimiter=";")
            writer.writeheader()
            writer.writerows(rows)
            result["csv"] = output.getvalue()
        return {"status": "SUCCESS", "result": result}

    if resource == "reports" and action == "read":
        return {
            "status": "SUCCESS",
            "result": {
                "report_id": 1,
                "name": "AgentGate Sample Report",
                "description": "Example report data"
            }
        }

    if resource == "reports" and action == "create":
        report_name = context.get("report_name")

        if not report_name:
            raise ValueError("report_name is required.")

        return {
            "status": "SUCCESS",
            "result": {
                "report_id": 2,
                "name": report_name,
                "message": "Report created successfully."
            }
        }

    raise ValueError("Unsupported tool action or resource.")
