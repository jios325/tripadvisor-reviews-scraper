# Contributing

Thanks for your interest in contributing! Here's how to get started.

## How to Contribute

1. **Fork** the repository
2. **Create a branch** for your feature or fix: `git checkout -b feature/my-feature`
3. **Make your changes** and test them
4. **Commit** with a clear message: `git commit -m "Add support for restaurant reviews"`
5. **Push** to your fork: `git push origin feature/my-feature`
6. **Open a Pull Request** against the `main` branch

## What We Need Help With

- **Query ID Updates**: TripAdvisor rotates their GraphQL query IDs periodically. If you notice the scraper failing, intercepting the new ID from browser DevTools and submitting a PR is extremely valuable.
- **New Location Types**: Support for restaurants, attractions, and airlines.
- **Export Formats**: Additional output formats (Parquet, SQLite, etc.).
- **Language Detection**: Improving the built-in language detection heuristic.
- **Tests**: Unit and integration tests.
- **Documentation**: Translations, tutorials, usage examples.

## Guidelines

- Keep changes focused. One PR per feature or fix.
- Follow existing code style (Python, type hints, dataclasses).
- Don't add heavy dependencies. The project intentionally has a minimal dependency footprint.
- Include a description in your PR explaining what changed and why.
- If updating the query ID, include the date you verified it.

## Reporting Issues

- **Scraper not working?** Check if the query ID has changed (see README for instructions). If confirmed, open an issue with the new working ID.
- **Bug reports**: Include your Python version, OS, and the full error traceback.
- **Feature requests**: Describe the use case, not just the feature.

## Code of Conduct

Be respectful. This is a small project — keep discussions constructive and welcoming.
