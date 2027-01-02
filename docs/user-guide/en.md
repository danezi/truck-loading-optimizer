# User guide

TLO computes load plans for trucks, vans and containers and shows, step by step, how to load
them. This guide is for planners who make the plans, loaders who load at the dock and private
people who want to know which van to rent.

!!! warning "Decision support, not certification"
    TLO helps you decide; it does not decide for you. A trained person must check and approve every
    plan and its load securing before loading and before the vehicle leaves. TLO does not certify
    load securing. The driver, the loader and the shipper stay responsible for a safe load, each in
    their role.

The pictures show the screens in English. Under **Settings**, **Language** switches between
English, French and German, **Units** between metric and imperial, and **Theme** between light,
dark and **Same as the device**. On small screens the menu shows short names, such as
**Plans** and **Lists**, and in a plan only icons.

## Who may do what

| You want to | Role you need |
| --- | --- |
| Read plans, follow the steps, use the dock mode | Planner, loader, driver, dock manager, QHSE or administrator |
| Add or change vehicles | Data manager or administrator |
| Make load lists | Planner, data manager or administrator |
| Compute plans | Planner or administrator |
| Connect other systems (API keys, webhooks) | Administrator of all sites |
| Set up company sign-in (single sign-on) | Administrator of all sites |

Buttons your role may not use are not shown. Ask your administrator for another role.

## Your first plan in ten minutes

You need the company number, your user name and your password from your administrator, the sizes
and weights of what has to go, and the registration papers of the vehicle.

### 1. Sign in

Open TLO in the browser. Enter the **Company number**, your **User name** and your
**Password**, then select **Sign in**. The device remembers the company number.

![The sign-in page](img/sign-in.png)

If your company has set up company sign-in, enter the **Company number** and select **Sign in
with your company account** instead. TLO shows the address of your company's sign-in page:
if it is the one your company uses, select **Continue**. You sign in there and come back to
TLO; your roles come from your company's directory. If TLO says **Your account has no access to
TLO yet**, ask your administrator to give your group a role. Administrators find the set-up in
the [single sign-on guide](../integration/sso.md).

### 2. Add a vehicle

Skip this when your fleet already has the vehicle. Open **Fleet** in the menu, then
**New vehicle**. Under **Choose a model**, pick the model nearest to your vehicle and select
**Use this model**, or select **Enter my own vehicle**.

Catalogue values are only a starting point. Every value shows its source: **Verified**,
**Unverified**, **Derived**, **Your value** or **Missing**. Compare them with the registration
papers, correct what differs, tick **I have compared these values with the papers of the
vehicle** when it is shown, and select **Save**. Take the empty weight from the papers. A vehicle with an estimated
empty weight is marked **Empty weight estimated**: its axle loads then rest on an estimate and the
plan shows a warning. Do not rely on its axle loads before you enter the empty weight from the
papers and the loads when empty from a weighing. The empty weight of a copied model counts as
estimated: once the vehicle is saved, open it again, set **Empty weight from** to **Registration papers** and enter the empty weight
from its papers.

Under **Axles and coupling**, enter for each axle its **Distance from the front wall**, measured to
the centre of the axle (negative when the axle is in front of the cargo space; for an axle group, to
the centre of the group), its **Permitted load** (registration papers or manufacturer's plate) and
its **Load when empty**. Tick **Steered** for the steering axle and **Driven** for the driven axle:
on most trucks and vans, the front and the rear axle.

The papers do not give the load when empty of each axle. Take it from the body builder's weighing
certificate, or weigh the vehicle one axle at a time, ready to drive (full tank, driver, tail lift
and equipment on board, as for the empty weight on the papers). Never guess it. TLO needs the load
when empty of at least one axle to check the axle loads: without it, it places nothing and says
that data is missing. With one axle known, TLO gives the other the rest of the empty weight, so that
value is only as good as the empty weight.

A truck with three or four axle groups (a tag or pusher axle, a twin front axle) also needs to
know how each extra axle shares the load with its neighbour: the ratio from the body builder or
the suspension maker, or a range when the pair does not equalise, and whether a liftable axle is
raised automatically, by hand or in an unknown way. These figures come with the vehicle data
(import or API); the form does not show them yet. Without them TLO places nothing on such a
vehicle and says why. With them it checks every ratio at both ends of its range and, unless the
driver keeps the lift axle lowered by hand, the axle raised as well (with an automatic control,
which lowers the axle under load, the axle beside it is not judged for overload then).

![Choosing a model from the catalogue](img/catalogue.png)

### 3. Make a load list

Open **Load lists**, then **New load list**, and enter the **Name of the list**. Add what has to
go:

- **Add an item**: name, size and weight of one piece with its packaging, and the number of
  pieces;
- **Common items**: everyday things with typical sizes and weights. These are estimates: measure
  your own things when you can;
- **Our articles**: the articles your company has saved;
- **Import a file**: a CSV or Excel file.

For a tour with several stops, select **Add a stop** and name each stop. The first stop is
unloaded first, so it is loaded last.

**Check the data** lists what must be fixed before the list can be saved (**Must be fixed**),
what looks wrong (**Please check**) and what is an estimate (**Estimated**). Select the button of
each finding to fix it, then select **Save**.

![A load list with its data check](img/load-list.png)

A customer may require that goods travel a certain way: a face toward the doors (labels to
scan), an axis along the direction of travel (long goods, panes on edge), or that they stay
reachable during the trip (inspection, customs). These requirements and the declared value of
the goods come through the API only (not the file import); the editor keeps them but does not
show them yet. The plan treats them as strict rules: goods that cannot be loaded that way stay
off the truck with the reason, and goods that must stay reachable carry nothing on top and keep
a free way to a rear or side opening. A line with a loading direction is never taken apart. To
keep a pane on edge, the article must also stay upright. The declared value is reported (total,
loaded, per stop) and, if you choose it, used by the value objective; it never changes a safety
check.

If an item is too large for the vehicle or its doors but the list says how it comes apart
(a bed in frames and slats; set through the API, the editor does not show it yet), the plan
loads it in parts and tells you, for each line, to take it apart before loading. It does not
when the parts would hide a rule of the item (lighter parts, a temperature range or dangerous
goods the parts do not carry). An item travels with all its parts or none. After you move
items by hand and recompute, a plan may load an item only in part; it then shows a warning
naming the missing parts.

### 4. Compute the plan

In the saved list, select **Compute a plan**; or open **Load plans** and select
**New load plan**. Choose the **Load list** and the **Vehicle**, enter the **Name of the plan**
and choose, under **When not everything fits**, what counts most (for example
**Load the most volume**). Mandatory items always have priority: the plan leaves other items out before them. Then select **Compute the plan**.

An independent check verifies every plan before you see it. A large load can take a few minutes.
**Stop waiting** only stops the waiting in your browser: the server may still finish the plan, which
then appears under **Load plans**. Look there before you compute it again.

![The form for a new load plan](img/new-plan.png)

### 5. Read the result

The plan opens. The badge next to its name gives the result of the independent check:

- **Rules met**: the plan meets every rule that TLO checks. Read its warnings before loading,
  such as **Gaps to secure** and estimated values: they need action or limit what the check could
  judge. A trained person must still approve the plan.
- **Incomplete**: what is planned meets every rule that TLO checks, but a mandatory item is left
  out. **Not planned** in the load list says what and why. A trained person must still approve
  the plan, and the missing item needs another vehicle or another trip.
- **Refused**: do not load. The check found a broken rule; **Show the findings** says which.
  Correct the data and compute the plan again. If the plan was refused because the rules changed
  after it was computed, **Compute again** makes a new plan with the current rules.
- **Not checked**: the plan has not been checked. Do not load it.

The top bar shows the space used, the load, the highest axle load and how many units are planned.
Then follow the loading steps, or open the dock mode at the loading bay.

![A plan whose rules are met](img/plan.png)

## Follow the loading steps

In the 3D view of a plan, press the play button or the Space bar to watch the units go in one by one, in
loading order. The arrow keys step forward and back, and the timeline jumps to any step. The faint
box shows where the next unit goes.

For each step, the details panel says:

- where the unit goes, measured from the front wall, the left wall and the floor;
- how it is turned;
- what it rests on;
- which voids to fill and what the check found.

The movement is only an illustration: only the final position is part of the plan.

The loading order can be followed through the vehicle's openings: at each step the unit has a
free way in through the rear doors, a side opening (curtainsider) or a roof opening, and nothing
loaded before it stands in that way. The plan uses only the openings you can open: in the
**Openings in use** card of the load list, tick the sides that can be opened at loading and at
each stop. Nothing ticked means the rear doors only, and the plan says so. A curtainsider with a
closed rear needs its sides ticked before it gets a plan. Items that must stay within reach
(dangerous goods, items the customer needs) use only the rear or a side that can be opened at
loading and at every stop, never the roof; if there is none, they are left out and the plan
says why. Tick a side for a stop only if it can be opened away from traffic.

A unit shown as loaded through the roof also needs lifting gear where it is loaded and, if it
is delivered from the roof, at its stop.

An item carried by hand through the rear doors is planned where a person can carry it: a free
lane at least 60 cm wide (wider than the item by 15 cm, at least 120 cm for an item two people carry)
leads from the doors to where you stand, and from there the item is within reach (about 60 cm
when you push it on the floor, less when you hold it or lift it above your shoulders) and at
most 25 cm to the side. Through a side door, an item carried by hand stays within reach of
that wall, from a dock or a platform at floor level; loading or unloading from the ground is
not checked.
When a side is open at loading, the **Forklift reach from the side wall** field of the
**Openings in use** card says how far your forklift sets a unit down from that wall; left empty,
120 cm is assumed and the plan says so. Lifting an item over lower ones is not planned.

In a multi-temperature vehicle with movable bulkheads, the plan chooses where each bulkhead stands
from the positions its rail allows, and puts every item in a compartment whose temperature suits it.
Items without a temperature range are kept out of frozen compartments when another compartment is
above 0 °C: give a range to anything that must not freeze. Then the app draws each bulkhead where
the plan sets it, in the 3D view and in the drawing, from the step at which it is set. The loading
step of the first item behind a bulkhead starts with the instruction, for example "Set bulkhead B1.
Front face 560 cm from the front wall, before this step."; a bulkhead with nothing behind it is
named on the last step and again when loading is done. Set each bulkhead just before the first item
behind it: through the rear doors the front compartment is loaded first. A bulkhead does not hold
the load: secure the items in each compartment on their own. The plan warns about the items that
rest against a bulkhead and gives the force they must be secured against; a void up to a bulkhead is
shown as "towards bulkhead B1 (do not brace against it)" with a locking bar in the side-wall rails
or direct lashing, never padding against the bulkhead. Once an item stands behind a bulkhead, the
plan counts that bulkhead as closed, so with several stops the front compartment needs its own side
door or the last deliveries. Give each compartment its evaporator (the refrigeration unit at the
headboard for the front one, the remote evaporator under the ceiling for the others) and each
bulkhead its return-air gap: the plan then keeps each evaporator inside its compartment, keeps the
air under it and at each bulkhead face free, and stops warning that the cooling is not verified.
Without a declared gap the plan keeps the rear-door air gap (at least 10 cm) at each face, so each
bulkhead takes about twice that length of floor. Give each compartment behind a bulkhead its own ATP
class from the certificate: the vehicle's class counts only for the front compartment, and items
with a temperature range are not placed behind a bulkhead in a band that goes below 0 °C unless that
compartment has its own class (a remote evaporator may only reach class A). Give each bulkhead its
weight in the vehicle data and say whether the registered tare includes it and, if you know it,
where it stood when the vehicle was weighed: the plan then follows how the bulkhead's weight shifts
the axle loads, the minimum on the steering axle included. Not sure whether the tare includes it, or
where it stood? Leave it unknown: the plan then checks both cases and the worse end of the cargo
space. A bulkhead outside the tare counts as load: the load in the top bar includes it ("bulkhead B1
80 kg included", also when you left the tare unknown) and the remaining payload is reduced by it; a
bulkhead in the tare is named there too, as it only shifts the axle loads. Without a weight the plan
warns that it is counted nowhere: then check the payload and the axle loads on the vehicle. Only a
rigid bulkhead counts as a separation between dangerous goods and food; a thermal curtain does not.
If no bulkhead position is possible on the vehicle (for example a side door along the whole rail),
the plan loads nothing and says why.

A reefer keeps free space for the cold air: under the ceiling, in front of the refrigeration
unit and in front of the doors, and along the walls if they are flat. Give the vehicle its own
air gaps (a reefer container counts too); without them the plan uses cautious defaults (22.5 cm under the ceiling, 10 cm at the
front and at the doors, none at ribbed walls) and says so. Goods in an air gap make the plan
invalid. Because the load does not touch the front wall, it needs its own securing there.

## Secure with top-over straps (pilot builds)

Without this mode the plan never lets a stack stand that could tip sideways. In development and
pilot builds the load list has a card **Load securing** with the switch **Allow top-over straps**;
release builds hide it until the strap values are compared with EN 12195-1. Turning it on opens
**Allow top-over straps?**, where you confirm three points before **Allow** works: straps whose
label shows at least the STF and LC the plan states are on hand, one for every listed strap;
edge protectors and tension indicators are on hand; and a trained person applies and checks the
straps. You can also give the STF and LC printed on your straps. They count only where lower than
the rule set's values: a lower STF makes the plan list more straps, a lower LC means no strap
counts at all. Turning the mode off forgets these values.

The mode needs lashing points of at least the rule set's LC on both sides and never applies to vans
of 3.5 t or less. With it on, the check may accept a single stack that would tip only sideways, but
only with the straps the plan lists; the plan page then says **Valid only with the listed straps**.
In the steps, the card of the unit a strap holds says "Once this unit is in: apply straps", before
the unit's details. Each strap has its place: across the load, its distance from the front wall, and
the two lashing points it runs between. If it cannot go exactly there, the plan is not valid. The
card also gives the tension range the indicator on the far side must show, and how to apply it: the
ratchet on one side only, changing sides from strap to strap; edge protectors on every edge the
strap crosses; tension by hand on the ratchet lever, never with an extension bar; keep the door
opening clear for units unloaded at an earlier stop; check and tension again after the first
kilometres and after each stop. If the check gives a listed strap no credit, the card says so in
red: do not rely on it, have the plan computed again. The 3D view draws each strap from its step on,
and the simple rental steps say the same in everyday words. The PDF lists the straps too: each with
its step, its place, the tension and the guidance, and drawn in the top view. The server accepts the
mode only where the operator has set `TLO_LASHING_MODE=pilot`; elsewhere it refuses a list with the
mode on. A unit that tips sideways on its own and that nothing else holds is placed centred between
two lashing points, with room beside it for the strap legs; a unit beside it must belong to the same
stop and stay below the strap. Under its position, the step card of the bottom unit of a strapped
stack says how precisely it must stand: which side to measure, its distance from the nearer side
wall at its front and rear end, and a margin, for example "its left side 90 cm from the left wall
at its front and rear end, within ±5 cm across and along". The check counted the straps with the
unit that far off its place; the margin is a project assumption, not a value of EN 12195-1, and is
not verified. Where another strapped stack, another strap or any other unit stands close, the card
gives no margin and says to place the unit exactly, and why. A unit on top of a strapped stack is
placed on the unit below exactly as shown, measured from that unit, not from the walls. The PDF says the same in
each step and in its strap list. Heavy units on a bare wooden floor often still need more
straps than fit; an anti-slip floor helps, but only where mats really lie under the whole footprint
of every unit. A trained person must apply and check every strap; this is not a certification of
load securing.

**Anti-slip mats.** Heavy units on a bare floor often need more straps than fit. With the mode on,
the card **Load securing** has the switch **Anti-slip mats are at hand**. The plan may then count a
unit standing on the floor on an anti-slip mat, where that lets fewer straps hold it or makes them
hold at all, and lists every mat it relies on: the plan page says **Valid only with the listed
securing equipment**, the PDF has a section “Securing equipment (required actions)”, and the
step card of that unit says **First lay an anti-slip mat** with the footprint the mat must cover,
before the unit goes in. The friction of a mat (0.6) is the manufacturers' minimum, not verified: a
mat works only dry, clean and intact, never wet, oily, icy or worn. A plan whose straps hold only
with a mat it does not list is refused, and the check says so. On a vehicle whose floor is declared
anti-slip, the plan says it is valid only with an intact, clean, dry floor surface. Mats are never
used in a cooled body, under a stack another stack shares, or under another stack's strap.

**Edge protectors.** Every unit a listed strap bears on gets an edge protector (an edge angle) on
each top edge the strap goes over, except drums and other round goods. It protects cartons, film,
unpacked or fragile goods from the strap, or the strap from the sharp edges of crates and steel
frames: either way a strap without it loses its tension or is cut, and the plan would not hold.
The plan lists one line per unit with the straps, under the same heading **Valid only with the
listed securing equipment**; the step card names the units under each strap; the PDF lists them in
“Securing equipment (required actions)”. Each protector must be at least as long as the strap is
wide plus the placement tolerance on each side. A plan that leaves one out is refused by the
check. The lashing mode is turned on only when edge protectors are at hand.

**Locking bars.** On a vehicle with rails in its side walls, a row with a deep void towards the
doors gets a locking bar across the body, right against its rear faces, in any mode. The plan
lists one line per bar under **Valid only with the listed securing equipment**: behind which
units, after which step, how far from the headboard, in which rail, and the force the bars set
there must take together, in daN. Compare that force with the rated blocking capacity (BC) on the
bars' labels (in daN) and the rail's rating: the plan claims no capacity. Insert each bar fully at both ends
and lock it, with no play, and check it again after the first kilometres; cartons, film and
fragile goods get a spreader board between the bar and the goods. If one bar is rated lower than
the force, set more bars in other rails at the same position or lash the row directly. A bar goes
only at a rail height at or above the centre of gravity of every unit it bears on; where a centre
of gravity is not declared, the plan takes it at mid-height and says so. Without declared rail
heights the plan gives the height band and says to use timber bracing if no rail lies in it. The
step card says **Once this unit is in: set locking bars**; the PDF lists the bars in “Securing
equipment (required actions)”. A plan that leaves a needed bar out is refused by the check.
With delivery stops, the check also reads the load left after each stop: a bar to set once a stop
is unloaded is listed “after unloading at stop …” (it is no loading step), a void towards the doors
that a stop opens is a warning for that stop, and each bar says what happens to it at the stops:
put back in the same place before driving on, stowed once its units are unloaded, or replaced by
another bar.

## Load at the dock with a tablet

**Dock mode**, next to the plan's status (or in the command palette, Ctrl+K), opens one step at a
time for the loading bay: a large card with the item, where it goes, how it is turned, what it rests
on and how its voids are secured, the 3D view showing the place, and two large buttons, **Previous**
and **Next**, that work with gloves. The arrow keys step too. After the last item the screen reminds
you to check the load securing before the doors close. **Plan** at the top, and **Back to the plan** at the end, go back to the plan. The screen
stays on while the dock mode is open, where the browser allows it.

![The dock mode at the loading bay](img/dock.png)

**Without a network.** A plan that is open stays on the screen with all its steps when the network
drops: the badge at the top says **No network**. Computing and saving wait until the network is
back. Do not reload the page while offline: for your data's safety TLO keeps no plan on the device,
so after a reload you need the network to sign in and open the plan again. You can install TLO on
the tablet's home screen (in the browser's menu: **Install app** or **Add to Home Screen**): it
then opens in its own window, also without a network.

## Which van do I need?

**Rent a van** in the menu helps when you move house or carry your own things. Choose the list of
your things (common things such as moving boxes or a washing machine are ready to pick, with
typical sizes), then the vehicles you can rent, and tell us whether you may drive trucks up to
7.5 t. **Find my vehicle** shows the smallest vehicle that takes everything and how much of its
space it fills, the smallest one your licence allows when that is a different one, and two trips
in a smaller vehicle with what goes in each trip. A vehicle your licence may not cover carries a
warning: ask the rental company before you book. **Show me how to load it** opens the steps on
your phone in everyday words: where each thing goes, how it stands, what it stands on and what to
do, such as filling a gap with full boxes or blankets, or holding it with a strap hooked to the
rings. At the end you get checks for before you drive off. Typical sizes are estimates: check that
each thing really fits. These are tips, not a guarantee: as the driver, you are responsible for a
safe load.

![What the rental flow answers](img/rental.png)

## Split a load over several vehicles

When a load list does not fit into one vehicle, open **Load plans** and select **Split over
several vehicles**. Choose the **Load list**, tick the vehicles that may be used under
**Vehicles that may be used** and choose under **What goes into one vehicle** what stays
together: **Each stop and each group** (the default), **Each stop** or **Only the pieces of each
line**. Then select **Split the load**.

TLO uses as few of the chosen vehicles as it can, plans each one and checks each plan
independently. The result shows the vehicles side by side, each with its fill rate, weight and
axle loads; **Open plan** opens a vehicle's plan like any other plan, saved under the name you
gave followed by the vehicle. **Some deliveries are split over several vehicles** names the stops or groups no chosen
vehicle could carry whole, and **Left over** lists what no vehicle takes, with the reason. A split
that fails its check saves no plan. As for every plan, a trained person must approve each plan
before loading.

## Compare plan variants

To see several ways of loading the same list, open **Load plans** and select **Compare
variants**. Choose the **Load list** and the **Vehicle**. To also see the load over the fewest
vehicles, tick one or more vehicles under **Further vehicles (optional)** and choose what stays
together, as for a split. Then select **Compare variants**.

TLO plans the list in up to three ways: **Maximum fill** (the most volume in the chosen
vehicle), **Fast loading** (identical pieces in walls and layers) and **Fewest vehicles** (over
as few of the chosen vehicles as possible). Each variant is checked independently and saved as a
plan under the name you gave followed by the variant; **Open plan** opens it like any other plan.
The table shows the same figures for every variant: vehicles used, pieces loaded, mandatory
pieces left over, space used, floor covered, weight, what is left and the highest axle load.
**Article or orientation changes** counts how often the loader changes to another article or turns
the pieces along the loading sequence: fewer is quicker to load, but it is not a time estimate.
**Best** marks the best value of a row, only among the variants that load every mandatory piece;
the axle row gets no mark, as every checked plan is within the limits. The payload and space left
are sums over the vehicles: space left in one vehicle cannot take goods of another. A variant the
check refuses saves no plan and is shown as refused; the others are kept. **Not computed** lists
the variants not computed, with the reason. As for every plan, a trained person must approve the
plan you choose before loading.

## Axle loads, centre of gravity and colours

During the steps, the details panel shows the axle loads, the load on board and the centre of
gravity of the load after the current step. In the 3D view a quartered disc marks the centre of
gravity, with a dashed line down to the floor. While loading, these figures are for information:
the check judges the full load and the load left after each stop. If an axle is beyond its limit,
carries too little (the steering axle needs a minimum share to steer and brake) or lifts off at a
step, the panel says so: do not move the vehicle in that state and have the
loading order checked. For a semi-trailer the figures assume it is coupled to its tractor. When the semi-trailer stands
on its landing legs, TLO does not check it: follow the site rules (trailer stand, support under the
nose).

Under **Display** → **Colours** you can colour the goods by stop, by type of goods, by fragility, or by
load versus capacity: how much each unit carries with the full load, against the limit the check
applies. A legend explains every colour with an icon and a text.

## Check the finished load

The tab **By unit** in the load list shows every unit in loading order, with its weight,
position, orientation and what it rests on. Select a unit there or click it in the 3D view: it is
outlined, what it rests on is outlined thinly, and the rest of the load fades. The details panel
then shows its size as loaded, its weight, what it rests on, what it carries, its neighbours and
the walls it touches, and the mass resting on it against the most it may carry, in kg. The check
also adds a margin for bumps on the road; the panel names it. Select a step number in the panel to
go to that unit, or **Clear selection** to end it. For a refused plan the list shows positions
only: they are not a loading instruction.

Filter the list by stop, by type of goods or for fragile goods only. Fragile means medium or high
fragility, glass, or fragility not declared, as the check then assumes limited stacking. The 3D
view fades what the filters leave out; **Clear filters** ends them. Under **Display**, **Section
from** and **Section to** cut a slice of the load along its length; **End section** shows it all
again. **Top** and **Doors** show the load from above and from the doors.

Without a selected step, **What is left** gives the remaining volume, the remaining weight and
the voids that cannot be used: too small, or out of reach from an opening. The remaining volume
is an upper bound: filling one space can block another. The remaining weight is the payload left;
axle loads and what the goods below may carry limit where it can go, so plan any added item again.

## Use the free space

The tab **Free space** in the load list shows the usable free spaces of a finished load, ranked:
first those reached directly from an opening, then by size. Each gives its size, whether it is
on the floor or on top of the load, and how much an item in it may weigh. Spaces that may take
no load are listed apart, as volume only. The weight is an estimate of the optimizer for an item
resting on the whole marked area: on top of the load it often holds on part of the space only,
and the text then gives the size of that area, which glows inside the space. Every item you add
is checked against all rules of the plan; its load securing must still be checked by a trained
person. The space you choose glows in the 3D view with its size; by default it is the first
space that may take a load.

**Gaps to secure** lists the voids the check wants secured, each with its step and the measure,
for example a dunnage bag or wedges, bracing, a locking bar, a timber beam, chocks, direct
lashing or moving units. Select a step to see its unit.

Under **Add an item**, choose one more piece of an article on board or a piece the plan left
out, then **Find places**. Every place offered has passed the check with the item. Choose one to
see it as a ghost in the 3D view, then **Load it here**: the plan with the item is checked again
and saved as a new plan, which opens with a link back to the first one. Nothing already loaded
moves, and the first plan stays as it is. If the check refuses the plan with the item, nothing
is loaded and the panel says so. Only
planners can add items. To add a new article, change the load list.

## Estimated values and AI

TLO always shows where a value comes from, so that you can tell a measured value from a guess:

- sizes and weights of **Common items** and of rental vehicles are typical values. A weight that
  nobody knows exactly is shown as a range with **(estimated)**, and the check uses, for each
  rule, the weight in that range that is worst for that rule;
- catalogue values carry their source, and **Unverified** values must be compared with the
  vehicle's papers;
- a vehicle without a known empty weight is marked **Empty weight estimated**, and the plan
  carries a warning: its axle loads rest on an estimate;
- when a value is missing, the check assumes the cautious case: for example, it limits stacking
  while the fragility of an item is unknown.

**AI is off by default.** Every part of TLO works with forms only, and the web app has no AI
features yet. The operator of your TLO installation can later turn on an AI assistant or photo
measurement of items. TLO then keeps these commitments:

- you always know when you are talking to an AI;
- the AI only fills in forms with proposals. Values that come from an AI are labelled as AI
  estimates, and nothing is used before you have checked and confirmed it;
- the AI never computes, changes or approves a load plan. Every plan is computed by the optimizer
  and verified by the independent check, whatever an AI proposed.

When the AI is unavailable, the forms keep working as usual.

## Connect other systems

An ERP, WMS or TMS can send load lists and read plans by itself. An administrator of all sites
sets this up in **Settings**, under **Manage API keys and webhooks**; an administrator of one site does
not see it, because a key or a webhook reaches every site.

- **API keys** tab: **Create key** asks for the system's name (e.g. *SAP ERP production*, never a
  person's name), its rights and how long it stays valid. The key is shown only once: copy it into
  the other system, then close the window with **I have stored it**, and clear the clipboard,
  whose history may keep it. TLO cannot show it again. **Rotate** gives a new key while the old
  one keeps working for the time you choose; **Revoke** stops a key at once.
- **Webhooks** tab: **Add webhook** sends events (*Plan ready*, *Loading finished*) to the other
  system's HTTPS address. Its signing secret is also shown once. Open a webhook to read its
  **Delivery log**, to **Send again** an event that was not delivered, to give it a **New
  secret** or to **Disable** it.

The developers of the other system find everything they need in the
[integration guide](../integration/index.md).

## Set up company sign-in

Your staff can sign in with your company's account instead of a TLO password. An administrator
of all sites sets this up in **Settings**, under **Set up single sign-on**. Your IT team gives you
the provider's details; the [single sign-on guide](../integration/sso.md) tells them what TLO
needs.

1. Choose the **Provider type**: **OpenID Connect** or **SAML 2.0**.
2. OpenID Connect: enter the **Issuer**, the **Client ID** and, if the provider gave one, the
   **New client secret**. TLO stores the secret encrypted and never shows it again, not even
   to you. SAML 2.0: give the **Metadata address** or paste the **Metadata document**, and the
   **Groups attribute**.
3. Under **Role rules**, each rule gives a **Role** to the people whose group is the **Value**. Limit a
   rule to a **Site** or a **Customer** to grant fewer rights. A rule that makes a whole group
   administrator of every site and customer is flagged: keep that group small. Select **Add rule** for more groups. People
   that no rule matches cannot sign in.
4. Select **Save**. TLO checks the provider at once, then shows the addresses to **Register at
   your provider**: copy them into the provider's settings. A new provider is saved switched off.
5. Once the addresses are registered, turn **Allow sign-in with this provider** on and select
   **Save** again.

Turn it off again to stop company sign-in for a while without losing the settings; **Remove
provider** deletes them. Both lock out people who sign in only through the provider, possibly
you: keep a TLO user name and password for at least one administrator.

## Protect personal data

Enter only what loading needs. In **Remarks** and in the names of lists, stops and plans, write no
names of people and no private addresses: a town or a customer number is enough. TLO records no
performance data of individual workers.

!!! warning "Decision support"
    A load plan must be checked by a trained person before the vehicle leaves. TLO does not
    certify load securing.

See also the [usability test script](usability-test.md) used to check that this guide works for
new users.
