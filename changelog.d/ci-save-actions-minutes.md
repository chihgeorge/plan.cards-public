### Changed
- CI uses fewer Actions minutes: a new push to a pull request cancels its run still in progress, and a pull request runs only the backend, frontend and deploy jobs its changed files need. A push to main and a run by hand still test everything.
