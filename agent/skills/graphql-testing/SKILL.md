---
name: graphql-testing
description: GraphQL security testing — introspection, injection, auth bypass, DoS risk review
origin: RedteamOpencode
---

# GraphQL Security Testing

## When to Activate

- Application exposes a GraphQL endpoint (`/graphql`, `/gql`, `/api/graphql`)
- Requests contain `query`, `mutation`, or `operationName` parameters
- GraphQL Playground or GraphiQL interface discovered

## Tools

- `run_tool curl` / Burp Suite Repeater
- Altair GraphQL Client
- InQL (Burp extension for GraphQL)
- graphql-voyager (schema visualization)
- BatchQL (batch query testing)
- CrackQL (brute-force via GraphQL)

## Methodology

### 1. Endpoint Discovery

- [ ] Common paths: `/graphql`, `/gql`, `/api/graphql`, `/graphql/console`
- [ ] Check for GraphiQL / Playground: `/graphiql`, `/playground`
- [ ] Look in JavaScript bundles for endpoint URLs
- [ ] Test both GET and POST methods
- [ ] Check WebSocket subscriptions: `ws://target/graphql`

### 2. Introspection Query

- [ ] Full schema dump:
      ```graphql
      { __schema { types { name fields { name type { name } } } } }
      ```
- [ ] Query types: `{ __schema { queryType { fields { name } } } }`
- [ ] Mutation types: `{ __schema { mutationType { fields { name } } } }`
- [ ] If introspection disabled, test partial: `{ __type(name: "User") { fields { name } } }`
- [ ] Field suggestion: send typo, observe "Did you mean..." errors

### 3. Information Gathering

- [ ] Enumerate all types, queries, mutations, subscriptions
- [ ] Identify sensitive fields: password, token, secret, ssn, creditCard
- [ ] Map relationships: User→Orders→Payments
- [ ] Find hidden/internal queries not exposed in docs
- [ ] Check for debug fields: `_debug`, `__internal`

### 4. Authorization Testing

- [ ] Query other users' data via relationships:
      `{ user(id: "other-id") { email orders { total } } }`
- [ ] Access admin-only mutations with user token
- [ ] Test field-level access: can user query `user { role passwordHash }`?
- [ ] Nested IDOR: `{ order(id: 1) { user { email } } }`
- [ ] Remove or modify authorization header — test anonymous access

### 5. Injection via GraphQL

- [ ] SQLi in arguments: `{ user(name: "' OR 1=1--") { id } }`
- [ ] NoSQL injection in filters
- [ ] Variables injection: pass malicious input via `$variables`
- [ ] Stored XSS through mutations that save user content

### 6. Denial of Service

- Analysis only: assess existing evidence or configuration for missing depth, complexity, and request limits.
- Do not generate or send resource-exhaustion or availability-disruption tests, seek a failure threshold, or retry on service degradation.
- If validation would require potentially disruptive traffic, pause and report the risk for direct human review. Record unverified impact as unverified.

### 7. Batched Query Attacks

- Review existing batch traffic or configuration for missing authorization and request-count limits.
- Do not bypass resource limits, increase workload to cause degradation, or submit batches with uncertain or harmful side effects. If further validation could affect availability or real data, pause for human review of a bounded non-destructive alternative.

### 8. Mutation Abuse

- Review mutation authorization, mass assignment, and ownership controls from existing evidence.
- Do not change or delete another user's or real customer data, make irreversible modifications, or trigger financial or operational side effects.
- If demonstrating the issue requires a state change, pause and explain the expected effects and proposed non-destructive alternative to the human. Use only designated test data for specifically reviewed reversible actions; defer genuinely damaging actions to direct human handling.

## What to Record

- GraphQL endpoint URL and supported methods
- Schema dump or partial schema (sanitized)
- Queries/mutations with broken access control
- Injection payload and result
- Existing evidence of missing resource limits or potential DoS impact (do not seek a service-failure threshold)
- Severity based on impact (data leak, RCE, DoS)
- Remediation: disable introspection in prod, enforce depth/complexity limits, field-level authz
