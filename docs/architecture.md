# Architecture

## Initial direction

The application will be organized into separate layers:

- **API:** HTTP routes and request/response validation.
- **Domain:** Promotion rules, cart models, and pricing concepts.
- **Engine:** Promotion eligibility, discount calculation, and best-price selection.
- **Persistence:** Versioned promotion rules and redemption records.
- **Tests:** Unit, integration, property-based, and concurrency tests.

## Core design principles

1. Use integer minor currency units (for example, paise) for monetary calculations.
2. Keep promotion evaluation deterministic.
3. Make stacking and item-allocation rules explicit.
4. Preserve promotion versions so historical quotes can be reproduced.
5. Test edge cases and competing promotion combinations before optimizing performance.

The detailed design will evolve alongside the implementation.
