# Promotion Engine

A simple promotion and pricing engine that finds the best discounts for a shopping cart while handling promotion rules, stacking, and eligibility.

---

## Promotion Types

| # | Promotion Type | Description | Example |
|---:|---|---|---|
| 1 | **Percentage Discount** | Applies a percentage-based discount to eligible products or categories. | 20% off shirts |
| 2 | **Fixed Discount** | Deducts a fixed amount from an eligible product's price. | ₹100 off a product |
| 3 | **Buy X Get Y** | Grants a free or discounted item when the required purchase quantity is met. | Buy 2 shirts, get the cheapest cap free |
| 4 | **Bundle Pricing** | Applies a predefined price to a qualifying combination of products. | Shirt + trousers for ₹1,500 |
| 5 | **Order Threshold** | Applies a discount when the cart value reaches a specified minimum. | ₹200 off orders above ₹2,000 |
| 6 | **Visit-Based Promotion** | Determines eligibility using customer visit count or monthly activity. | Special offer on the fifth visit |
| 7 | **Customer Usage Limit** | Restricts how frequently a customer can redeem a promotion. | One redemption per customer every 30 days |

### Promotion Constraints

| Constraint | Behaviour |
|---|---|
| **Item-Level Exclusivity** | A cart unit cannot be consumed by multiple non-stackable promotions. |
| **Exclusivity Groups** | Promotions in the same exclusive group cannot be applied together. |
| **Priority** | Promotion priority is considered when resolving competing valid combinations. |
| **Eligibility Rules** | Product, category, quantity, cart value, and customer conditions determine promotion eligibility. |
| **Deterministic Selection** | Valid combinations are evaluated using consistent tie-breaking rules. |

---

## System Architecture

The application separates API handling, promotion evaluation, pricing optimization, and transaction management.

| Component | Responsibility |
|---|---|
| **FastAPI** | Exposes pricing and promotion management endpoints. |
| **Rule Engine** | Loads and evaluates promotion rules. |
| **Eligibility Evaluator** | Validates promotion conditions against cart and customer data. |
| **Optimization Engine** | Finds the lowest valid price while respecting promotion constraints. |
| **Discount Allocator** | Distributes discounts across cart lines accurately. |
| **Database** | Persists promotion versions, quotes, and redemption records. |
| **Redis** | Supports caching or coordination where configured. |

The pricing flow follows:

**Cart Request → Rule Evaluation → Conflict Resolution → Price Optimization → Discount Allocation → Quote Response**


---

## Pricing Formulas

All monetary values use integer minor units to avoid floating-point precision errors.

| Calculation | Formula |
|---|---|
| Percentage Discount | \(D = P \times r / 100\) |
| Fixed Discount | \(D = \min(P,F)\) |
| Bundle Discount | \(D = \max(0,\sum P_i-B)\) |
| Order Threshold | Apply discount if \(S \geq T\) |
| Final Cart Total | \(Total = Subtotal - TotalDiscount\) |
| Partial Refund | \(Refund = LinePrice - AllocatedDiscount\) |

### Best-Price Optimization

\[
C^*=\arg\min_{C\in ValidCombinations}Total(C)
\]

The optimizer selects the lowest-priced valid combination while respecting eligibility, stacking, exclusivity, and item-usage constraints.

### Exact Discount Allocation

\[
\sum_{i=1}^{n}d_i=D
\]

Allocated line discounts must always add up exactly to the original order-level discount.
---

## Project Structure

```text
Promotion-Engine/
│
├── app/
│   ├── api/             # Request/response schemas and API endpoints
│   ├── core/            # Application configuration
│   ├── db/              # SQLAlchemy models and database sessions
│   ├── domain/          # Cart, Money, and promotion rule models
│   ├── engine/          # Candidate generation, optimization, allocation, and trace
│   ├── repositories/    # Rule version store and quote repository
│   ├── services/        # Pricing, publishing, redemption, refund, and returns
│   └── main.py          # FastAPI application entry point
│
├── migrations/          # Alembic database migrations
├── scripts/             # Benchmark and concurrency test scripts
├── tests/               # Unit, golden, property-based, and integration tests
├── docs/                # Architecture documentation
│   └── architecture.md
│
├── requirements.txt     # Runtime dependencies
├── requirements-dev.txt # Development and testing dependencies
├── alembic.ini          # Alembic configuration
└── README.md
```

### 1. API Documentation

The application exposes its core functionalities through FastAPI REST endpoints, including pricing, promotions, publishing, redemption, and refunds. Swagger UI provides interactive API testing and documentation.

<img width="364" height="638" alt="image" src="https://github.com/user-attachments/assets/1a625976-4228-4deb-99ad-f194418699ab" />

### 2. Best-Price Optimization

The engine evaluates eligible promotion combinations and selects the combination that produces the lowest valid cart total while respecting stacking and exclusivity constraints.

<img width="964" height="360" alt="image" src="https://github.com/user-attachments/assets/95f0d031-62be-4c62-9034-6295f0c0b12c" />
<img width="945" height="626" alt="image" src="https://github.com/user-attachments/assets/f3b8102a-d037-4ce2-9ab8-c8ce14765930" />

### 3. Promotion Decision Trace

Every pricing decision includes an explanation of applied and rejected promotions, including discount amounts and conflict reasons. This makes promotion selection transparent and auditable.

<img width="1165" height="1350" alt="image" src="https://github.com/user-attachments/assets/59e79fad-ad25-48fd-bcc4-908b3fe12938" />

### 4. Greedy vs Optimal Pricing

The optimizer evaluates competing promotion combinations instead of selecting discounts individually. This avoids greedy decisions and ensures the lowest valid cart price.

<img width="1200" height="760" alt="image" src="https://github.com/user-attachments/assets/e4dcfc26-bbbf-43e1-830a-41b6e5e53d25" />

### 5. Promotion Versioning

Promotion rules are published as versioned configurations. Each quote records the rule version used, ensuring consistent pricing and historical reproducibility.

<img width="800" height="1350" alt="image" src="https://github.com/user-attachments/assets/28e56132-1dec-4c87-a9ca-07151f26cf9a" />

### 6. Historical Quote Replay

Quotes can be replayed using their original promotion rule version. This ensures historical pricing decisions remain reproducible even after new rules are published.

<img width="1300" height="2163" alt="image" src="https://github.com/user-attachments/assets/6969881c-901f-450f-81fd-eac7fdd6a4f0" />

### 7. Discount Allocation

Order-level discounts are distributed across eligible cart lines while maintaining exact monetary totals and avoiding rounding discrepancies.
<img width="1300" height="2904" alt="image" src="https://github.com/user-attachments/assets/a419b96c-4c68-4138-8b73-560d5832048a" />
<img width="1300" height="1415" alt="image" src="https://github.com/user-attachments/assets/8be98eee-0297-4e18-9e34-f91a9e8e1a7c" />

## **EVIDENCES**

### **1. Golden Cart Tests**
<img width="1140" height="1030" alt="Golden Cart Tests" src="https://github.com/user-attachments/assets/1fdc6e14-438b-4778-98c7-c1c67741b212" />

### **2. Deterministic Pricing**
<img width="1140" height="370" alt="Deterministic Pricing" src="https://github.com/user-attachments/assets/5c0c56a2-e24e-4501-aacb-1aede4607707" />

### **3. Version Publishing and Replay**
<img width="1140" height="450" alt="Version Publishing and Replay" src="https://github.com/user-attachments/assets/0edc0f20-b2fa-4b0e-aad1-eec167bc8130" />

### **4. Exact Discount Allocation**
<img width="1140" height="910" alt="Exact Discount Allocation" src="https://github.com/user-attachments/assets/f64defa1-7e4e-4dde-b2a9-a394f195ac3d" />

### **5. Concurrent Redemption**
<img width="1140" height="390" alt="Concurrent Redemption" src="https://github.com/user-attachments/assets/08038b97-38a3-4135-be73-87a7da7c75e2" />

### **6. Performance benchmark**
<img width="1140" height="490" alt="image" src="https://github.com/user-attachments/assets/035d2a1d-ce6e-4e5f-9daf-3676182b43b5" />









