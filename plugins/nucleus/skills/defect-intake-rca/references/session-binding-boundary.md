# Session Binding baseline Boundary

defect intake workflow keeps only the `sessionBinding` shape:

- `available`
- `unavailable`
- `notRequired`

defect intake workflow does not discover native session ids, transcript paths, transcript hashes, or provider event formats. session binding workflow owns real session binding collection.

Standalone and local runs may use `notRequired`. PMS-driven runs that explicitly require session binding must block when the binding is unavailable.
