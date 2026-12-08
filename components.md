# Model components for step 3d: which part of a weather, climate, atmospheric or optical-turbulence model a work
# develops, modifies, evaluates or compares. Not the subject (the topic tree) nor what the work contributes (step 3b).
# '- Name: definition' per component; the definitions are shown to the model, so say what belongs where. Every edit
# makes step 3d relabel all papers on its next run.

- Turbulence & boundary-layer mixing: Planetary boundary layer (PBL) schemes and turbulence closures that mix momentum, heat and moisture vertically: K-theory, TKE schemes (Mellor-Yamada, MYNN), nonlocal and eddy-diffusivity mass-flux (EDMF) schemes, boundary-layer height formulations, and subgrid-scale models for large-eddy simulation.
- Surface layer & surface fluxes: How a model computes fluxes and profiles between the surface and the lowest model level: Monin-Obukhov similarity, stability functions, roughness lengths, bulk transfer coefficients.
- Convection: Cumulus and convection parameterizations, shallow or deep: mass-flux schemes, entrainment and detrainment, convective triggers and closures.
- Clouds & microphysics: Cloud microphysics schemes (bulk or bin), cloud fraction and cloud macrophysics, fog, precipitation formation, aerosol-cloud interactions.
- Radiation: Shortwave and longwave radiative transfer schemes and their coupling with clouds, aerosols and the surface.
- Land surface & soil: Land surface models with their soil, vegetation, snow and surface hydrology; the surface energy balance over land.
- Urban & canopy: Urban canopy models and representations of buildings or forest canopies in models.
- Orography & gravity waves: Terrain in models, orographic and non-orographic gravity-wave drag, subgrid orography.
- Ocean, waves & sea ice: Coupling with the ocean, the ocean mixed layer, surface waves and sea ice; air-sea exchange as modelled.
- Dynamical core & numerics: The governing equations a model solves and how: discretization, grids and vertical coordinates, time stepping, advection schemes, filters, nesting, and the model code and its performance.
- Data assimilation & initialization: Initial conditions: data assimilation methods, observation operators, nudging, initialization and spin-up.
- Ensembles & stochastic physics: Ensemble generation, initial-condition and model perturbations, stochastic parameterizations and the representation of model uncertainty.
- Whole model & forecast system: A complete model or forecasting system with no single component in focus: model descriptions and overviews, configuring or comparing full models, end-to-end machine-learning weather models and emulators, post-processing of model output.
- Optical turbulence parameterization: Formulas and models that derive the refractive index structure parameter (Cn2) or other optical turbulence quantities from meteorological fields, measured or modelled (e.g. from model output or surface-layer data). Not measuring or profiling Cn2 with instruments, nor analysing links or telescopes for a given turbulence strength.
- Optical propagation models: Simulations of light propagating through turbulence: phase screens, wave-optics and beam propagation codes, models of scintillation and beam wander developed or evaluated as simulation tools. Not designing or analysing communication, imaging or sensing systems with standard propagation formulas.
