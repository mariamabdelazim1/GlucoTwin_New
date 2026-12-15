# Architecture

```text
React website ----\
                   >---- Node application API ---- PostgreSQL
Flutter mobile ---/              |
                                  +---- private Python prediction service
```

The web and mobile clients communicate only with the application API. The application API owns authentication, authorization, persistence, and audit records. For on-demand patient glucose forecasts, it sends five-minute input arrays to the private Python service for physiological parameter inference and trajectory simulation.

PostgreSQL stores original patient events independently of the training-data layout. The API builds a forecast from stored CGM, confirmed meal consumption, insulin doses, and confirmed basal delivery. It writes the input snapshot and forecast points transactionally after Python inference succeeds. Bolus and basal optimization remain research workflows.

Model artifacts and Python dependencies must never be shipped in the React or Flutter bundles.
