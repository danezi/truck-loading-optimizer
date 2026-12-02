# Requirements Specification – Intelligent Truck Loading Optimization System

> **Translation.** This is an English translation of the French specification (`SPECIFICATION_FR.md`), which is authoritative. If the two differ, the French version applies.

Nov 27, 2026 · @Yo · Version 1.0

## Summary

The system computes a safe and optimal load plan for any vehicle in the fleet within a few seconds, then guides the forklift operator package by package in a 3D simulation. It captures the know-how of experienced loaders and makes it available to every new employee.

**Problem.** Today, the quality of a load depends on individual experience. A poorly designed load costs in three ways: lost space (extra trucks), damaged goods (crushed cartons, broken glass, leaks) and legal risks (axle overload, insufficient load securing, prohibited mixing of dangerous goods).

**Solution.** A web and mobile platform made up of six building blocks:

1. **Fleet master data**: trucks, trailers and containers registered with dimensions, payload, axles and equipment.
2. **Goods master data**: any type of load (cartons, pallets, rolls, drums, long goods, machines, packaged bulk) with weight, dimensions, contents and handling rules.
3. **Smart data entry**: ERP/WMS import, conversational assistant, dimension measurement by photo or depth camera.
4. **Optimization engine**: maximizes the number of packages or the volume loaded while complying with physical, regulatory and delivery constraints.
5. **Step-by-step 3D simulation**: clear loading instructions, centre of gravity and axle loads in real time.
6. **Documents and learning**: load plan, load distribution plan, load securing instructions, field feedback that improves the system.

**Two audiences, one engine.** The same product serves large logistics accounts, small delivery companies and private individuals. A private individual who is moving house can, for example, check before booking which rental van (car-sharing such as cambio, a conventional rental company) will be enough for all their belongings.

**Targeted benefits** (to be validated in the pilot phase): a better fill rate, less breakage, zero axle overloads detected at roadside checks and a shorter training time for new forklift operators.

**Approach.** Delivery in four work packages, from the prototype already built to an industrialized product integrated into the information systems of large logistics accounts.

## 1. Context, stakes and objectives

Truck loading is a very hard combinatorial optimization problem (3D "bin packing" or "container loading problem"), which today is solved mostly by experience. The project aims to turn this implicit knowledge into a reliable, explainable tool that anyone can use.

### 1.1 Field observations

- The know-how of experienced loaders is not documented: it leaves with them (departure, sickness, temporary staff, activity peaks).
- Item data is often incomplete: missing dimensions or weights, unqualified contents, unknown packaging strength.
- Existing planning tools require clean data and remain poorly suited to the loading dock (tablet, gloves, noise, speed).
- Errors are expensive: an extra truck, breakage claims, fines for overloading, vehicle immobilized during a load securing inspection.

### 1.2 Measurable objectives

| No. | Objective | Indicator | Pilot target (to be confirmed with the client) |
| --- | --- | --- | --- |
| O1 | Load more per trip | Volume and weight fill rate | +5 to +10 points vs client baseline |
| O2 | Reduce breakage | Damage claims per 1,000 packages | −30 % |
| O3 | Load in compliance | Plans with axle or payload overload | 0 % |
| O4 | Train faster | Time until a new forklift operator loads alone | −50 % |
| O5 | Plan faster | Computation time of a semi-trailer plan | < 10 s (standard case) |
| O6 | Make data reliable | Items with complete dimensions and weight | > 98 % |

The numerical targets are working assumptions: they will be set with each client after measuring the starting situation (4 to 6 weeks of data).

## 2. Scope, stakeholders and users

The system covers load preparation, from the order until the truck departs. Route optimization (routing) and transport management (TMS) remain out of scope, but the system interfaces with them.

### 2.1 In scope

- Rigid trucks, semi-trailers (standard, mega, reefer), road trains, vans, ISO shipping containers, swap bodies.
- Multi-stop loading (delivery order), multi-vehicle loading (splitting an order across several trucks).
- All load units: packages, pallets, non-palletized goods, cylinders, long objects, machines.
- Generation of loading documents and load securing instructions.

### 2.2 Out of scope (version 1)

- Liquid or powder bulk in tankers, exceptional transport (out of gauge), air freight (ULD).
- Certified load securing calculation that engages the vendor's liability: the system assists, the human validates.
- Control of loading robots (possible as an extension).

### 2.3 User profiles

| Profile | Main need | Usage context |
| --- | --- | --- |
| Forklift operator / loader | Know which package to place, where and how | Rugged tablet or smartphone at the dock, gloves, noise |
| Dock supervisor | Validate plans, handle exceptions | Desktop workstation and tablet |
| Transport planner | Choose the vehicle, distribute orders | Workstation, integrated with the TMS |
| Safety / QHSE manager | Load securing, axle and ADR compliance | Reports, audits |
| Item data manager | Complete dimensions, weights, rules | Back office, photos |
| Client administrator | Fleet, sites, permissions, integrations | Back office |
| Driver | View the plan and instructions, sign | Smartphone |

### 2.4 Stakeholders

Logistics management (sponsor), warehouse operations, IT department (integration, security), QHSE, ADR safety adviser, employee representatives (introduction of a work assistance tool), cargo insurer.

### 2.5 Customer segments

The product is designed as a single engine with three interface levels, from the most complete to the simplest.

| Segment | Example | Main need | Envisaged offer |
| --- | --- | --- | --- |
| Large logistics accounts | Logistics service providers, retailers, manufacturers | Fill rate, compliance, IS integration, multi-site | Annual licence per site, integration, support |
| Carriers and delivery firms with small trucks | Delivery SMEs, tradespeople, last mile | Load quickly and without breakage, order of stops | Monthly subscription per vehicle or user |
| Private individuals and very small businesses | Moving house, furniture purchase, trade fair | Know which vehicle to rent and how to fit everything in | Free or pay-per-use |
| Rental and car-sharing partners | cambio, van rental companies | Help the customer choose the right category, fewer unsuitable bookings | White-label integration in the booking journey |

For private individuals, the interface hides the technical notions (axles, ADR, BCT) but the engine still applies the same stability and protection rules.

## 3. Functional requirements

Each requirement has an identifier and a MoSCoW priority: **M** = must have, **S** = should have, **C** = could have.

### 3.1 Fleet master data (FL)

| ID | Requirement | Prio |
| --- | --- | --- |
| FL-01 | Create, modify, archive a vehicle: make, model, registration number, body type (curtainsider, van, reefer, flatbed, container) | M |
| FL-02 | Usable internal dimensions (L × W × H), dimensions and position of the doors and side openings | M |
| FL-03 | Weights: GVW, tare, payload, permissible loads per axle or axle group, minimum load on the steering and drive axles | M |
| FL-04 | Geometry: position of the axles and of the fifth wheel or kingpin, overhang | M |
| FL-05 | Floor: permissible load (kg/m², forklift point load), material, friction coefficient | S |
| FL-06 | Equipment: lashing points (number, position, capacity), rails, bars, double deck, tail lift, body certification (EN 12642 L/XL) | S |
| FL-07 | Prohibited or reduced zones: wheel arches, refrigeration unit, movable partitions, multi-temperature | M |
| FL-08 | Library of standard models (standard semi-trailer, mega, 7.5 t rigid truck, 3.5 t van, 20'/40'/40' HC containers), copyable and adjustable | M |
| FL-09 | Vehicle availability (site, date) and link with the TMS | C |

### 3.2 Goods master data (MA)

| ID | Requirement | Prio |
| --- | --- | --- |
| MA-01 | Item record: reference, description, load unit type, dimensions, gross weight, photo(s) | M |
| MA-02 | Contents: category (glass, electronics, food, liquid, chemical…), fragility, sensitivity to humidity and temperature | M |
| MA-03 | Packaging: type (single or double wall corrugated carton, wooden crate, drum, film), compression strength (BCT or ECT), maximum bearable load | M |
| MA-04 | Orientation: allowed rotations, "this way up" required, must not be laid flat | M |
| MA-05 | Stacking: stackable yes/no, maximum number of tiers, maximum weight on top, "nothing on top" | M |
| MA-06 | Off-centre centre of gravity (machines, furniture) and handling points | S |
| MA-07 | Dangerous goods: UN number, ADR class, packing group, quantities | M |
| MA-08 | Declared value, customer requirements (loading direction, accessibility) | C |
| MA-09 | History: recorded damage, dimension corrections | S |

### 3.3 Order entry and preparation (SA)

| ID | Requirement | Prio |
| --- | --- | --- |
| SA-01 | Automatic import of orders from ERP, WMS or TMS (API, EDI, file) | M |
| SA-02 | Manual entry and CSV/Excel import with consistency checks | M |
| SA-03 | Conversational assistant (text and voice) to add, modify, prioritize packages and choose the vehicle | S |
| SA-04 | Dimension measurement by photo (smartphone) or by a measuring station (depth camera, dimensioner) | S |
| SA-05 | Flagging of missing or suspicious data before computation (e.g. a 2 m³ carton weighing 0.5 kg) | M |
| SA-06 | Priorities: mandatory, desired, optional packages | M |
| SA-07 | Desired position constraints: on the floor, on top, near the doors, left or right side | S |

### 3.4 Plan computation (CA)

| ID | Requirement | Prio |
| --- | --- | --- |
| CA-01 | Automatic computation of the plan for a chosen vehicle | M |
| CA-02 | Recommendation of the most suitable vehicle among the available fleet | S |
| CA-03 | Distribution across several vehicles while minimizing their number | S |
| CA-04 | Configurable objective: number of packages, volume, weight, value, priority | M |
| CA-05 | Several variants compared (e.g. maximum fill vs fastest loading) | C |
| CA-06 | Explanation of each package not loaded (precise reason) | M |
| CA-07 | Instant recomputation after a change (package added, missing, broken) | M |
| CA-08 | "Loading in progress" mode: recompute the remainder when reality deviates from the plan | S |

### 3.5 Simulation and guidance (SI)

| ID | Requirement | Prio |
| --- | --- | --- |
| SI-01 | Interactive 3D view (rotation, zoom, section, view from the door) | M |
| SI-02 | Step-by-step playback: play, pause, forward, back, speed | M |
| SI-03 | Text and visual instruction per package: position, orientation, support, load securing | M |
| SI-04 | Colours by stop, by type or by fragility | M |
| SI-05 | Centre of gravity and axle loads updated at each step | M |
| SI-06 | Manual modification (move, rotate, exclude a package) with immediate rule checking | S |
| SI-07 | Validation by scan: the forklift operator scans the package, the system shows its place | S |
| SI-08 | Simulation of unloading stop by stop | C |

### 3.6 Documents and traceability (DO)

| ID | Requirement | Prio |
| --- | --- | --- |
| DO-01 | PDF load plan (views, ordered list, instructions) | M |
| DO-02 | Load distribution plan (according to VDI 2700 sheet 4) | M |
| DO-03 | Load securing instructions: recommended means, indicative number of straps, blocking zones | S |
| DO-04 | End-of-loading photos, signature of the driver and the dock supervisor | S |
| DO-05 | Export to TMS/ERP, archiving, audit trail of changes | M |
| DO-06 | Dashboard: fill rate, breakage, loading time, plan/actual deviations | S |

### 3.7 Load list (LI)

The user must be able to describe everything they want to load, in the way that suits them, before any computation.

| ID | Requirement | Prio |
| --- | --- | --- |
| LI-01 | Entry of a free-form list: one object per line with quantity, dimensions, weight, contents and remarks | M |
| LI-02 | Catalogue of common objects with editable typical dimensions and weights (moving box, washing machine, refrigerator, sofa, mattress, bicycle, pallet…) | M |
| LI-03 | Entry by voice, through the assistant, by photo or by file import, all leading to the same list | S |
| LI-04 | Grouping by room, customer or stop; marking of essential objects and optional objects | S |
| LI-05 | Objects that can be dismantled: entry of the assembled shape and the dismantled shape (e.g. bed, wardrobe); the system indicates when dismantling is necessary | S |
| LI-06 | The list remains editable at any time; each change triggers a new computation | M |

### 3.8 Final check and free spaces (CF)

Once the plan is complete, the user must be able to check everything in detail and see exactly where space is left, to handle small last-minute objects in real life.

| ID | Requirement | Prio |
| --- | --- | --- |
| CF-01 | Summary view of the completed load: full list with position, orientation, placement rank, weight and supports of each object | M |
| CF-02 | Selection of an object in the 3D view or in the list: detailed record (dimensions, weight, load received / permissible, neighbours) | M |
| CF-03 | Filters and views: by stop, by type, fragile objects only, section view by length slice, top view, view from the door | M |
| CF-04 | Computation and display of free spaces: each void is shown in 3D with its usable dimensions (L × W × H) and the load it can take | M |
| CF-05 | Ranking of free spaces by size and by accessibility from the door | S |
| CF-06 | Final indicators: remaining volume, remaining weight, unusable voids (too small or inaccessible) | M |
| CF-07 | "Field check" mode: the user ticks or scans each object actually loaded; deviations are flagged | S |
| CF-08 | End-of-loading photo attached to the plan (evidence, claims) | S |

### 3.9 Filling the remaining spaces (RP)

The system must help make use of the remaining space, without breaking the rules already complied with.

| ID | Requirement | Prio |
| --- | --- | --- |
| RP-01 | Quick addition of an extra object after the computation: the system proposes the possible locations, ranked, without moving what is already loaded | M |
| RP-02 | Reverse question: "what else fits?" → list of pending objects or catalogue objects that fit in the voids | S |
| RP-03 | If an object fits nowhere, minimal proposal: move a few objects, dismantle, or switch to the next larger vehicle | S |
| RP-04 | Voids also serve safety: the system proposes filling them with soft objects or dunnage when they compromise stability | M |

### 3.10 "Will it fit?" mode for rentals (LO)

A private individual or a small business must know, before booking, which rental vehicle is enough for their belongings. cambio, for example, offers vehicles from small cars up to vans ([source](https://www.berlin.de/tourismus/infos/sharing/carsharing/6286438-5695777-cambio.html)), grouped into price classes ([source](https://www.mivodo.com/carsharing/anbieter/cambio/)).

| ID | Requirement | Prio |
| --- | --- | --- |
| LO-01 | Catalogue of vehicle categories of partner rental companies: usable volume, internal dimensions, door opening, payload, required driving licence | M |
| LO-02 | Computation of the smallest vehicle into which everything fits, with fill rate, and of the alternative "a smaller vehicle in two trips" | M |
| LO-03 | Side-by-side comparison of 2 or 3 categories: what fits, what remains, free space | S |
| LO-04 | Check of passage through the doors (long or tall objects, tilting required) and of the interior height | M |
| LO-05 | Licence check: alert if the load requires a vehicle that a category B licence does not allow to be driven | M |
| LO-06 | Simple step-by-step instructions for self-loading, without jargon, with blocking and strapping tips | M |
| LO-07 | Sharing of the plan by link (friends helping with the move) | C |
| LO-08 | Direct link to the booking at the partner rental company, without the system handling payment for the rental | C |
| LO-09 | Vehicle data comes from the rental companies (partnership agreement or verified survey), never from unflagged estimates | M |

## 4. Goods and protection against damage

The system must load any type of goods, not only cartons, and guarantee that neither the packaging nor the contents are damaged. Each load unit is described by a geometric model, a strength model and rules related to its contents.

### 4.1 Load unit types

| Type | Geometric model | Specific rules to handle |
| --- | --- | --- |
| Carton, package | Rectangular box | Compression strength, orientation, stacking, humidity |
| Pallet (EPAL 1200 × 800, industrial 1200 × 1000, half pallet) | Rectangular box with base | Forklift handling (fork direction), stackability pallet on pallet, load overhang |
| Wooden crate, pallet box, plastic container | Rigid rectangular box | High strength, high own weight |
| Cylinder: roll, coil, drum | Cylinder upright or lying | Blocking mandatory if lying, rolling direction transverse or longitudinal, nested stacking |
| Long objects: tubes, profiles, timber, panels | Elongated rectangular box | Multiple supports, maximum overhang, side loading |
| Bags, big bags | Deformable box | Limited stacking height, support over the full surface |
| IBC 1,000 L | Rectangular box | Liquid (sloshing effect), on the floor, ADR possible |
| Machines, equipment | Bounding box + off-centre centre of gravity | Own lashing points, nothing on top, declared CoG |
| Roll containers, roll cages | Box on wheels | Brakes, blocking with bars, not stackable |
| Furniture, irregular objects | Bounding box or composite shape | Fragile zones (corners, glass panes), protection, nesting possible |

The system must accept new types defined by the administrator (shape, default rules), without development.

### 4.2 Strength of cardboard packaging

A crushed carton is the main cause of breakage in stacking. For each carton, the system computes the maximum load it can bear, then checks that the cumulative load on top of it never exceeds that value.

**Strength estimate (BCT).** If the supplier does not provide the measured value, the system estimates it with the simplified McKee formula from the edge crush test value of the corrugated board (ECT), its thickness and the perimeter of the box ([source](https://research.gatech.edu/sites/default/files/2021-06/effects-of-moisture-content-on-box-compression-strength.pdf)):

```latex
BCT = 5{,}87 \times ECT \times \sqrt{Z \times t}
```

Where Z is the perimeter of the base and t the board thickness (original units: lb, lb/in, in; converted to N and mm in the system).

**Permissible load in transport.** The laboratory value is reduced by factors: humidity, storage time, overhang on the pallet, cross stacking, as done by palletization software on the market ([source](https://www.scribd.com/document/448642012/TOPS-pack-pdf)). Humidity weighs heavily: a carton loses half or more of its strength when relative humidity rises from 50 % to 90 % ([source](https://repository.up.ac.za/server/api/core/bitstreams/6f377e8a-42a7-4ffe-991b-0671f2d64b90/content)).

```latex
F_{adm} = \frac{BCT \times k_{humidité} \times k_{durée} \times k_{débord} \times k_{gerbage}}{S}
```

Related requirements:

- **EM-01 (M)**: order of priority of the data → measured BCT > estimated BCT (ECT known) > conservative default value according to the carton class (single, double, triple wall).
- **EM-02 (M)**: the safety factor S and the k factors are configurable per client, per season (humidity) and per transport type (reefer = humid).
- **EM-03 (M)**: computation of the load transmitted by each package to those that carry it, distributed in proportion to the support areas and propagated down to the floor.
- **EM-04 (S)**: penalty if a carton straddles two packages or overhangs (loss of edge strength).
- **EM-05 (S)**: vertical acceleration while driving (shocks, potholes) is taken into account by a configurable dynamic factor.

### 4.3 Contents and protection rules

The contents determine default rules, which can be modified item by item.

| Contents category | Default rules |
| --- | --- |
| Glass, ceramics, mirrors | "This way up" required, nothing on top or very limited load, never in the first row against the door, lateral blocking |
| Liquids (beverages, oils, cleaning products) | Upright, preferably at the bottom, never above sensitive products (risk of leakage) |
| Electronics, valuable equipment | Sensitive to shocks and humidity, never under liquids, central zone (less vibration) |
| Food | Separation from chemical, odorous and dirty products, temperature compliance, cleanliness |
| Pharmaceuticals | Controlled temperature, batch traceability |
| Chemicals and dangerous goods | ADR rules (§ 5.4), accessibility in case of incident |
| Heavy loads, metal | On the floor, in the centre and on the longitudinal axis, high density = little stacking on top |
| Textiles, light and bulky items | On top, filling of voids |
| Furniture | Protection of corners and surfaces, "this way up" often required |

- **CO-01 (M)**: compatibility matrix between categories (prohibited, allowed with distance or separation, allowed).
- **CO-02 (M)**: "never above" and "never next to" rules between categories.
- **CO-03 (S)**: experience feedback is taken into account: an item that is often damaged receives stricter rules (subject to human validation).

### 4.4 Temperature and cold chain

The ATP agreement defines classes of insulated and refrigerated equipment, for example FRA or FRC ([source](https://docshipper.com/glossary/atp-agreement-perishable-definition-logistique/)).

- **TE-01 (M)**: each item has a temperature range; the system rejects a vehicle whose class or temperature is not suitable.
- **TE-02 (S)**: multi-temperature compartments with movable partitions.
- **TE-03 (S)**: compliance with air circulation in reefers: free space under the ceiling, in front of the refrigeration unit and along the walls, without blocking the return air ([source](https://www.gcca.org/sites/default/files/GCCA%20Refrigerated%20Transportation%20Best%20Practices%20Guide%20_%20v3.0.pdf)).

### 4.5 Missing data

- **DM-01 (M)**: without dimensions, the item cannot be placed; the system proposes measurement by photo or manual entry.
- **DM-02 (M)**: without a weight, an estimated value (typical density of the category × volume) is used, marked "estimated" and flagged on the plan.
- **DM-03 (M)**: without fragility information, the conservative assumption applies (limited stacking), never the optimistic assumption.

## 5. Physical and regulatory constraints

A plan is only valid if it complies with legal weights, the distribution over the axles, the stability of each package and the load securing requirements. The rules differ from country to country: they are stored as versioned rule sets, and the system applies the strictest one of the countries crossed.

### 5.1 Legal weights and dimensions

- In international traffic, Directive 96/53/EC limits 5- or 6-axle combinations to 40 tonnes ([source](https://questions.assemblee-nationale.fr/dyn/13/questions/QANR5L13QE112866.pdf)).
- 44 tonnes are only allowed internationally for combinations with 5 or more axles, with a 3-axle tractor, in intermodal transport of containers or swap bodies ([source](https://questions.assemblee-nationale.fr/q16/16-1666QE.htm)).
- Some countries allow more on their territory. Example: in France, between 40 and 44 tonnes, the drive axle is limited to 12 tonnes and a tridem to 27 tonnes ([source](https://www.normandie.developpement-durable.gouv.fr/IMG/pdf/Plaquette_ministere.pdf)).
- The directive is being revised at European level ([source](https://data.consilium.europa.eu/doc/document/ST-15611-2025-INIT/fr/pdf)): the rules must be updatable without redeployment.

| ID | Requirement | Prio |
| --- | --- | --- |
| RG-01 | Check of the total weight, the payload and the axle loads according to the country and the type of operation | M |
| RG-02 | Rule sets per country, versioned and dated, maintained by the vendor | M |
| RG-03 | Computation with the actual tare of the vehicle and the tractor, fuel and equipment | S |

### 5.2 Load distribution over the axles

VDI 2700 sheet 4 describes how to establish load distribution plans; its January 2026 version replaces the 2012 version ([source](https://www.dinmedia.de/en/technical-rule/vdi-2700-blatt-4/395633030)). It aims to prevent the permissible loads from being exceeded and insufficient load on the steering or drive axle ([source](https://www.verkehrsrundschau.de/nachrichten/recht-geld/vdi-aktualisiert-regeln-zur-ladungssicherung-im-lkw-3800826)).

For a vehicle with two support points (fifth wheel and axle group, or front and rear axle), the load on the rear support is computed from the position of the centre of gravity:

```latex
F_{arrière} = m \cdot g \cdot \frac{x_{G} - x_{A}}{x_{B} - x_{A}} \qquad F_{avant} = m \cdot g - F_{arrière}
```

- **RE-01 (M)**: computation of the axle loads for the complete plan and after each delivery stop (a partial unloading can create an overload or unload the steering axle).
- **RE-02 (M)**: position of the centre of gravity in length, width and height; alert in case of a lateral offset or a high CoG (risk of rollover).
- **RE-03 (M)**: concentrated loads: a heavy machine with a small footprint is checked against the vehicle's permissible load curve (manufacturer's diagram).
- **RE-04 (S)**: vehicles with more than two supports (rigid truck with trailer, lift axles): generalized static model.

### 5.3 Load securing and load safety

In Germany, calculation practice uses 0.8 g forwards and 0.5 g rearwards and sideways; other European countries use 1.0 g forwards ([source](https://tis-gdv.de/?p=39087)). Standard EN 12195-1 governs the calculation of blocking and lashing forces ([source](https://knowledge.bsigroup.com/products/load-restraining-on-road-vehicles-safety-calculation-of-securing-forces/standard)). An EN 12642 XL body must withstand 50 % of the payload on the front wall, 40 % on the sides and 30 % at the rear ([source](https://www.tuev-nord.de/en/company/traffic/manufacturers/whole-vehicles/type-approvals-special-vehicles-commercial-vehicles-motorbikes/safety-of-loads/tests-of-vehicle-bodies)). Common anti-slip mats offer a friction coefficient of at least 0.6 ([source](https://spanset.com/uploads/cms-files/fr/ft-grip-g.pdf)).

**Tipping criterion** for a package subjected to an acceleration of coefficient c (b = width in the direction considered, h\_G = height of the centre of gravity):

```latex
\frac{b}{2\,h_{G}} \geq c \quad \Rightarrow \quad \text{colis stable sans arrimage contre le basculement}
```

| ID | Requirement | Prio |
| --- | --- | --- |
| AR-01 | Choice of the set of acceleration coefficients (VDI, CTU, country) | M |
| AR-02 | Computation of blocking by the front wall according to the body certification (L, XL, value in daN) | M |
| AR-03 | Void detection: flag any void larger than a configurable threshold, propose airbags, chocks or bars | M |
| AR-04 | Tipping check package by package, forwards and sideways | M |
| AR-05 | Indicative estimate of the number of straps (frictional or direct lashing) according to EN 12195-1, with configurable friction coefficients | S |
| AR-06 | Recommendation of anti-slip mats, edge protectors, locking bars | S |
| AR-07 | The result is decision support: mandatory validation by a trained person | M |

### 5.4 Dangerous goods (ADR)

- Table 7.5.2.1 of the ADR sets the mixed loading prohibitions according to the danger labels ([source](https://www.techniques-ingenieur.fr/en/resources/article/ti593/transporting-dangerous-goods-what-are-your-obligations-fic1076/v1/our-advice-3)).
- § 7.5.4 requires precautions with respect to foodstuffs for classes 6.1, 6.2 and certain class 9 substances: a partition at least as high as the packages, separation by other packages, or a distance of at least 0.8 m ([source](https://www.hse.gov.uk/CDG/commonproblems/foodstuffs.htm)).

| ID | Requirement | Prio |
| --- | --- | --- |
| AD-01 | ADR 7.5.2 mixed loading matrix built in and updated with each edition of the ADR | M |
| AD-02 | Separation from food according to 7.5.4 (partition, intermediate packages or 0.8 m) | M |
| AD-03 | Computation of ADR points (exemption 1.1.3.6) and alert on orange-plate marking | S |
| AD-04 | Dangerous packages placed accessibly, "this way up" respected, never under heavy loads | M |
| AD-05 | Mandatory validation by the safety adviser or an authorized person | M |

### 5.5 Static stability and handling

| ID | Requirement | Prio |
| --- | --- | --- |
| ST-01 | Configurable minimum support area (by default 70 to 80 %) and support of all four corners for rigid loads | M |
| ST-02 | Permissible floor load (kg/m²) and forklift point load on the floor | S |
| ST-03 | Handling feasibility: achievable placement order (no "floating" package), fork entry direction, door height | M |
| ST-04 | Ergonomics: maximum height for manual placement according to weight (thresholds set by the client and occupational health) | S |
| ST-05 | Loading from the rear, from the side (sliding curtainsider) or from the top depending on the vehicle | S |

## 6. Optimization engine

The engine combines a fast constructive heuristic and an improvement metaheuristic: this is the approach that works in production, because the problem is strongly NP-hard ([source](https://arxiv.org/html/2504.04421v3)) and must integrate many real-world constraints.

### 6.1 Objectives

The objectives are ranked, with the order configurable per client:

1. Comply with all hard constraints (safety, legal, protection of goods).
2. Load all mandatory packages.
3. Maximize the chosen objective: number of packages, volume, weight or value.
4. Optimize secondary criteria: low and centred centre of gravity, few voids, fast loading (identical packages grouped), regular walls.

### 6.2 Hard and soft constraints

| Hard constraints (never violated) | Soft constraints (penalized) |
| --- | --- |
| Vehicle dimensions, no overlap | Grouping by reference |
| Payload, axle loads | Ideal centre of gravity |
| Required orientation, "nothing on top" | Desired position (door, top, bottom) |
| Packaging strength | Residual voids below the alert threshold |
| Minimum support area, tipping | Ergonomic placement height |
| Delivery order (no blocked package) | Number of handling operations |
| ADR and food compatibility, temperature | Estimated loading time |

### 6.3 Algorithms

- **Construction**: placement on "extreme points" (Crainic, Perboli, Tadei), a problem-independent rule that accepts additional constraints ([source](https://iris.polito.it/retrieve/handle/11583/1512183/47303/extr-points-crainic-perboli-tadei-final.pdf)). This is the basis of the current prototype.
- **Improvement**: adaptive large neighbourhood search (ALNS), beam search or genetic algorithm on the order and orientation of the packages, with a time budget.
- **Wall or layer construction** for homogeneous loads (pallets, identical cartons): faster for the forklift operator to execute.
- **Exact model** (integer linear programming) for small instances and to measure the gap to the optimum; the literature proposes models with stability and load-bearing strength ([source](https://www.scielo.br/j/pope/a/3Fcz83HRMVSZP7f6J6SNZLp/)).
- **Reinforcement learning** as an option (phase 4): recent work can handle several container sizes and stability constraints ([source](https://www.ijcai.org/proceedings/2026/479)), but many models only work for the container size seen during training ([source](https://arxiv.org/html/2409.05344v2)).
- **Multi-vehicle**: assignment of orders to vehicles (minimize the number or the cost), then loading of each vehicle.
- **Online re-optimization**: if a package is missing, broken or arrives in addition, recomputation of the remainder while keeping what is already loaded.

### 6.4 Performance and quality requirements

| ID | Requirement | Target |
| --- | --- | --- |
| OP-01 | Computation time, semi-trailer, up to 300 packages | < 10 s |
| OP-02 | Computation time, up to 1,000 packages | < 60 s |
| OP-03 | Recomputation after a minor change | < 3 s |
| OP-04 | Quality on public benchmark sets from the literature and on 50 real client cases | Published gap, on par with market tools |
| OP-05 | Reproducibility: same data and parameters = same plan | Fixed seed |
| OP-06 | Explainability: reason for each non-loading and each constrained choice | 100 % of unloaded packages |
| OP-07 | Independent validation: a separate checking module re-verifies each plan before publication | Mandatory |

## 7. Artificial intelligence

AI serves three uses: understanding packages (vision), talking with the user (assistant) and learning from experts. It never decides on safety alone: every plan is computed and verified by the deterministic engine.

### 7.1 Vision: dimensions, contents, condition

A single photo does not give the scale. A known reference or a depth measurement is therefore needed. Three levels are planned:

| Level | Hardware | Principle | Target accuracy (to be validated in testing) |
| --- | --- | --- | --- |
| N1 | Smartphone, printed marker (ArUco) or A4 sheet | Homography from the reference, automatic edge detection | ± 2 cm |
| N2 | Smartphone with LiDAR sensor | Point cloud, minimum bounding box | ± 1 cm |
| N3 | Fixed station with depth camera, in line with the scale | Oriented bounding box and volumetric weight, as demonstrated with an Intel RealSense D415 ([source](https://proceedings.spiedigitallibrary.org/profile/metin.kahraman-4005056)) | ± 0.5 cm |

For the image alone, research is progressing: Parcel3D (KIT/FZI) reconstructs the shape of a package, intact or damaged, from a single RGB image, with a public dataset and code ([source](https://a-nau.github.io/parcel3d)).

| ID | Requirement | Prio |
| --- | --- | --- |
| VI-01 | Measurement of the three dimensions with a confidence score; human validation if confidence is low | M |
| VI-02 | Real-time mode (camera) and image import mode | M |
| VI-03 | Reading of handling pictograms (fragile, this way up, do not stack, keep dry) and ADR labels to propose the rules | S |
| VI-04 | Reading of barcodes and labels (SSCC, reference) to link the photo to the item | S |
| VI-05 | Detection of damaged packaging on receipt, with archived photo (evidence in case of a claim) | C |
| VI-06 | Non-rectangular shapes (cylinders, irregular objects): estimate of the shape and the bounding box | S |
| VI-07 | Validated measurements enrich the item master data (one measurement serves all subsequent shipments) | M |

### 7.2 Conversational assistant

A language model translates requests into structured actions (add a package, change vehicle, impose a position). It never computes the plan itself, because these models degrade on large combinatorial instances ([source](https://arxiv.org/html/2601.06502)).

| ID | Requirement | Prio |
| --- | --- | --- |
| AS-01 | Natural language understanding: quantities, dimensions and units, weight, contents, stop, constraints ("nothing on top", "at the door") | M |
| AS-02 | Function calling against a strict schema; every action is validated by the server and confirmed to the user | M |
| AS-03 | Follow-up questions when data is missing | M |
| AS-04 | Explanation of results: "why is this package not loaded?", "what must be removed to add X?" | S |
| AS-05 | Multilingual (at least French, German, English, Polish, Romanian, Turkish) and voice control at the dock | S |
| AS-06 | Degraded operation without AI: all actions remain possible via forms | M |

### 7.3 Learning the know-how

This is the direct answer to the initial problem: capturing what the best loaders do.

- **AP-01 (M)**: recording of the manual corrections made to plans (move, rotation, refusal) with their reason.
- **AP-02 (S)**: adjustment of the weights of the scoring function based on these corrections, validated by an expert before going into production.
- **AP-03 (C)**: imitation learning on plans produced by experts, used to propose variants.
- **AP-04 (S)**: feedback loop: each reported damage is linked to the plan and to the position of the package in order to detect missing rules.
- **AP-05 (M)**: every learned rule is readable, versioned and reversible (no black box).

## 8. Information system integrations

A large account only adopts the tool if it fits into its existing flows without re-entering data. Integration is done through a documented REST API and standard connectors.

| ID | System | Flow | Prio |
| --- | --- | --- | --- |
| IN-01 | Public REST API (OpenAPI), webhooks | All functions accessible via API; "plan ready", "loading completed" notifications | M |
| IN-02 | ERP (e.g. SAP S/4HANA) | Item data, orders, plan feedback | M |
| IN-03 | WMS | Picking waves, dock staging order aligned with the loading order | M |
| IN-04 | TMS | Available vehicles, routes and order of stops, fill rate feedback | M |
| IN-05 | EDI (EDIFACT, e.g. despatch advice) | Import of shipments from ordering customers | S |
| IN-06 | CSV / Excel files | Import and export for clients without integration | M |
| IN-07 | Scanning terminals (GS1/SSCC barcodes) | Package-by-package validation at the dock | S |
| IN-08 | Dimensioners and scales | Automatic dimensions and weights on receipt | S |
| IN-09 | Vehicle telematics | Measured axle loads (if sensors), position | C |
| IN-10 | Corporate directory (SSO SAML / OpenID Connect) | Authentication and roles | M |

## 9. Non-functional requirements

For a large company, reliability, security and compliance matter as much as the functions.

### 9.1 Performance and availability

| ID | Requirement | Target |
| --- | --- | --- |
| NF-01 | Service availability (operating hours) | ≥ 99.9 % |
| NF-02 | Screen response time | < 1 s for 95 % of requests |
| NF-03 | Smoothness of the 3D view on a standard tablet, 500 packages | ≥ 30 frames/s |
| NF-04 | Offline mode at the dock: viewing the plan and validation by scan, synchronization when the network returns | Mandatory |
| NF-05 | Scalability: hundreds of sites, thousands of plans per day | Horizontal architecture |
| NF-06 | Backups and recovery: RPO / RTO | ≤ 1 h / ≤ 4 h |

### 9.2 Security

- **SE-01 (M)**: encryption in transit (TLS 1.2+) and at rest, hosting in the EU.
- **SE-02 (M)**: fine-grained roles and permissions per site, client and function; tamper-proof audit log.
- **SE-03 (M)**: annual penetration tests, vulnerability management, secure development.
- **SE-04 (S)**: path to ISO/IEC 27001 certification (often required in tenders) and NIS2 compliance for the clients concerned.
- **SE-05 (M)**: strict isolation of data between clients (multi-tenant).

### 9.3 Data protection (GDPR)

- **PD-01 (M)**: minimization: the system mainly processes goods data; personal data is limited to accounts, signatures and logs.
- **PD-02 (M)**: photos must not be used to identify people; automatic blurring of faces and licence plates if needed.
- **PD-03 (M)**: record of processing activities, data processing agreement (Art. 28), configurable retention periods.

### 9.4 European AI Regulation (AI Act)

Annex III classifies as high-risk the systems that allocate tasks based on individual behaviour or that monitor and evaluate the performance of workers ([source](https://ogletree.com/?p=89498)). For these systems, the obligations will apply from 2 December 2027 ([source](https://ogletree.com/insights-resources/blog-posts/eu-nears-approval-of-agreement-to-delay-rules-for-ai-use-in-employment-decisions/)).

- **IA-01 (M)**: design choice: the product optimizes the loading, not the people. Indicators remain aggregated per dock or per site, without individual ranking of forklift operators, in order to stay outside the high-risk category.
- **IA-02 (M)**: if a client requests individual indicators, a prior legal analysis and informing the employee representatives are required.
- **IA-03 (M)**: transparency: the user knows when they are talking to an AI and which data comes from an AI estimate.
- **IA-04 (S)**: training of users in the use of AI (AI literacy obligation already in force).

### 9.5 Ergonomics and accessibility

- **ER-01 (M)**: interface usable with gloves: touch targets of at least 44 px, high contrast, readable in full sunlight and in a dark dock.
- **ER-02 (M)**: a new user creates a simple plan without training in less than 10 minutes (user test).
- **ER-03 (S)**: interface translated into the languages of the sites; metric and imperial units.
- **ER-04 (S)**: WCAG 2.2 level AA compliance for desktop screens.

### 9.6 Software quality

- **QL-01 (M)**: automated test coverage of the engine ≥ 85 %, reference case bench replayed with each release.
- **QL-02 (M)**: each plan is re-verified by a validator independent of the engine (see OP-07).
- **QL-03 (S)**: versioning of the rules and the engine: an archived plan can be recomputed identically.

## 10. Technical architecture and data model

The architecture separates computation (engine), checking (validator) and AI (vision, assistant), so that each building block can evolve without calling the safety of the plans into question.

[Diagram not exported: target architecture · 4 channels, 6 services, 4 data building blocks\]

The engine is the only building block that produces a plan; the validator re-verifies it before any publication; AI feeds the data but never decides on placement.

### 10.1 Recommended technology choices

| Layer | Recommendation | Reason |
| --- | --- | --- |
| Interface | React + TypeScript, Three.js, progressive web app (PWA) | A single code base for desktop, tablet and smartphone; offline mode |
| Business API | Java Spring Boot or Python FastAPI | Enterprise standards, integration ecosystem |
| Engine | Prototype in Python, production version in Rust or C++ exposed via gRPC | Intensive computation, guaranteed response times |
| Data | PostgreSQL, S3-compatible object storage hosted in the EU, Redis | Reliability, complex queries, cache |
| Events | RabbitMQ or Kafka | Decoupling from ERP/WMS/TMS, webhooks |
| Vision | PyTorch (detection, segmentation, reconstruction), ARKit / ARCore on mobile, ONNX at the edge | Up-to-date models, local execution possible |
| Assistant | Language model via an abstraction layer, function calling | Independence from the provider |
| Operations | Kubernetes, CI/CD, OpenTelemetry | Scalability, observability |

### 10.2 Data model (main entities)

| Entity | Key attributes |
| --- | --- |
| Site | Address, docks, time zone, default rule sets |
| Vehicle model | Type, usable dimensions, doors, GVW, tare, axles, body certification, lashing points, load curve |
| Vehicle | Registration number, model, site, availability, deviations from the model |
| Item | Reference, unit type, dimensions, weight, contents, packaging, BCT/ECT, orientation, stacking, ADR, temperature range, photos |
| Measurement | Item, source (photo, LiDAR, station), values, confidence, validated by, date |
| Shipment | Lines (item, quantity), stop, priority, delivery window, customer requirements |
| Load plan | Vehicle, shipments, objective, parameters, engine and rule versions, status, signatures |
| Placement | Plan, package, x/y/z position, orientation, placement rank, supports, load received, load securing instruction |
| Rule set | Country or client, version, effective date, contents (weights, axles, ADR, compatibilities) |
| Correction | Plan, user, action, reason, date |
| Damage | Package, plan, position, photo, declared cause |

## 11. Acceptance criteria and indicators

Acceptance takes place in three stages: automated test bench, pilot at a client site, then measurement of the gain over 3 months compared with the starting situation.

### 11.1 Technical acceptance

| Area | Acceptance criterion |
| --- | --- |
| Plan validity | 0 overlaps, 0 payload or axle exceedances, 0 "nothing on top", ADR or temperature violations over 1,000 test cases |
| Packaging strength | Cumulative load ≤ permissible load for 100 % of packages; physical tests on 10 real references |
| Optimization quality | Fill rate at least equal to that of expert loaders over 50 replayed real loads |
| Field feasibility | 20 plans actually loaded without a blocking modification |
| Vision | Measurement error within the level's target (§ 7.1) on 200 reference packages |
| Assistant | ≥ 95 % of typical requests correctly understood on a corpus of 300 multilingual sentences |
| Performance | Targets OP-01 to OP-03 and NF-01 to NF-03 met |

### 11.2 Operating indicators (dashboard)

| Indicator | Definition |
| --- | --- |
| Fill rate | Volume and weight loaded / vehicle capacity |
| Trucks avoided | Difference in the number of vehicles vs the previous method |
| Breakage rate | Damage reported per 1,000 packages, per contents category |
| Compliance | Plans with an axle, load securing or ADR alert / total |
| Plan adherence | Deviations between plan and reality (out-of-sequence scans) |
| Loading time | Average duration per dock and per vehicle type (aggregated, never per person) |
| Data quality | Complete items / total, validated photo measurements |
| CO₂ avoided | Estimate based on avoided trips |

## 12. Schedule, work packages and deliverables

The project proceeds in four work packages totalling about 14 months after the prototype. Each work package ends with a decision gate. The durations are estimates for a typical team: one product manager, three to four developers, one vision specialist, one part-time logistics expert.

[Diagram not exported: roadmap · 4 work packages, 3 decision gates\]

The pilot of work package 1 at a real client site is the decisive gate: it provides the gain figures used to sell to large accounts.

| Work package | Deliverables | Exit criterion |
| --- | --- | --- |
| WP 0 · Prototype (completed) | Demonstration web application: extreme point engine, step-by-step 3D view, rule-based assistant, photo measurement, this specification | Demonstration to a first target client |
| WP 1 · Pilot MVP | Fleet and item master data, engine v1 (carton strength, axles, ADR, temperature), PDF plan and load distribution plan, CSV import, tablet PWA | Pilot validated at one site: 50 real loads, measured gains |
| WP 2 · IS and AI | Public API, ERP/WMS/TMS connectors, SSO, multilingual LLM assistant, vision levels 1 and 2, multi-vehicle, security and GDPR | IS acceptance at the client, penetration tests passed |
| WP 3 · Expertise | Learning from expert corrections, measuring station, online re-optimization, dashboards, breakage feedback | Gain confirmed over 3 months, multi-site rollout |

## 13. Risks, limitations and responsibilities

The main risk is not the algorithm but data quality and adoption in the field.

| Risk | Impact | Mitigation measure |
| --- | --- | --- |
| Wrong or incomplete item data | Infeasible plans, breakage | Consistency checks, conservative default values, photo measurement, clean-up campaign at start-up |
| Real packages differ from the model (deformed, bulging, film) | Deviations during loading | Configurable tolerances, "recompute the remainder" mode |
| Poorly estimated dynamic stability (braking, cornering, vibrations) | Falling packages, accident | Standard coefficients, tipping check, load securing instructions, human validation |
| Overestimated carton strength (humidity, long storage) | Crushing | Reduction factors, safety factor, breakage experience feedback |
| Rejection by forklift operators ("I know better") | Tool not used | Co-design with the experts, free manual modification, learning from their corrections |
| AI error (measurement, understanding) | Wrong data | Confidence score, confirmation, AI never decides on safety |
| Regulatory changes (96/53, ADR every two years, AI Act) | Non-compliance | Versioned rule sets, contractual regulatory monitoring |
| Dependency on an AI provider | Cost, availability | Abstraction layer, degraded mode without AI |
| Legal liability in case of an accident | Dispute | Contractual clauses: decision support tool, validation by the loader |

**Responsibilities.** The loader, the carrier and the driver remain responsible for the load and its securing under applicable law. The system provides a plan, checks and documented recommendations. The validated and signed plan is archived as evidence of due diligence.

**Accepted limitations in version 1.** No certified load securing calculation, no dynamic finite element simulation, approximate geometric models for very irregular objects.

## 14. Glossary and references

### 14.1 Glossary

| Term | Definition |
| --- | --- |
| 3D-BPP / CLP | Problem of placing 3D objects into one or more containers (bin packing, container loading) |
| ADR | European Agreement concerning the International Carriage of Dangerous Goods by Road |
| ALNS | Adaptive large neighbourhood search, an improvement metaheuristic |
| ATP | Agreement on the International Carriage of Perishable Foodstuffs and on the Special Equipment to be used for such Carriage |
| BCT / ECT | Box compression strength / edge crush resistance of corrugated board |
| CoG | Centre of gravity |
| Homography | Transformation that maps a plane in the image to a real plane, used to measure from a reference |
| Extreme points | Candidate placement positions generated by projecting the corners of the packages already placed |
| SSCC | GS1 Serial Shipping Container Code of a logistic unit |
| VDI 2700 | Series of German guidelines on load securing |

### 14.2 Main references

- Bortfeldt, Wäscher: [Constraints in container loading – a state-of-the-art review](https://www.bohrium.com/paper-details/constraints-in-container-loading-a-state-of-the-art-review/813261621777399809-12367), EJOR 2013.
- Crainic, Perboli, Tadei: [Extreme Point-based Heuristics for Three-Dimensional Bin Packing](https://iris.polito.it/retrieve/handle/11583/1512183/47303/extr-points-crainic-perboli-tadei-final.pdf), INFORMS JoC 2008.
- [Cargo Stability in the Container Loading Problem](https://rd.springer.com/chapter/10.1007/978-3-319-71583-4_23), Springer.
- [One4Many-StablePacker](https://www.ijcai.org/proceedings/2026/479), IJCAI 2026; [GOPT](https://arxiv.org/html/2409.05344v2); [Packing Configuration Trees](https://arxiv.org/html/2504.04421v3).
- [Parcel3D, KIT/FZI](https://a-nau.github.io/parcel3d), CVPR Workshops 2023.
- [VDI 2700 sheet 4: 2026-01](https://www.dinmedia.de/en/technical-rule/vdi-2700-blatt-4/395633030); [EN 12195-1](https://knowledge.bsigroup.com/products/load-restraining-on-road-vehicles-safety-calculation-of-securing-forces/standard); [acceleration coefficients (TIS-GDV)](https://tis-gdv.de/?p=39087); [EN 12642 (TÜV Nord)](https://www.tuev-nord.de/en/company/traffic/manufacturers/whole-vehicles/type-approvals-special-vehicles-commercial-vehicles-motorbikes/safety-of-loads/tests-of-vehicle-bodies).
- Directive 96/53/EC: [2023 ministerial answer](https://questions.assemblee-nationale.fr/q16/16-1666QE.htm); [44 t conditions in France](https://www.normandie.developpement-durable.gouv.fr/IMG/pdf/Plaquette_ministere.pdf).
- ADR: [food precautions 7.5.4 (HSE)](https://www.hse.gov.uk/CDG/commonproblems/foodstuffs.htm).
- McKee formula and humidity: [Georgia Tech](https://research.gatech.edu/sites/default/files/2021-06/effects-of-moisture-content-on-box-compression-strength.pdf); [University of Pretoria](https://repository.up.ac.za/server/api/core/bitstreams/6f377e8a-42a7-4ffe-991b-0671f2d64b90/content).
- AI Act: [postponed timeline (Ogletree)](https://ogletree.com/insights-resources/blog-posts/eu-nears-approval-of-agreement-to-delay-rules-for-ai-use-in-employment-decisions/).
- Cold chain: [GCCA, Refrigerated Transportation Best Practices Guide](https://www.gcca.org/sites/default/files/GCCA%20Refrigerated%20Transportation%20Best%20Practices%20Guide%20_%20v3.0.pdf).

The standards cited are paid documents: the values quoted here come from secondary sources and must be verified against the official texts before development.
