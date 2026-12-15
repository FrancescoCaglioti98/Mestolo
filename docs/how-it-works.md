# How Mestolo works

This guide explains what Mestolo does for you during a normal week and how it decides what goes on your shopping list and what it thinks is in your pantry. For installation, see the [README](../README.md). The full specification (in Italian) is in [`PIANO.md`](../PIANO.md).

- [The idea](#the-idea)
- [A typical week](#a-typical-week)
- [Recipe book](#recipe-book)
- [Weekly plan and "Suggest meals"](#weekly-plan-and-suggest-meals)
- [Shopping list](#shopping-list)
- [Check before you go](#check-before-you-go)
- [Pantry estimate](#pantry-estimate)
- [Today](#today)
- [Cooking mode](#cooking-mode)
- [Barcodes and Bring!](#barcodes-and-bring)
- [Without a network](#without-a-network)
- [Product decisions you can change](#product-decisions-you-can-change)

## The idea

Most meal planners fail because they need constant bookkeeping: confirming every meal, typing every quantity, keeping the pantry in sync. Mestolo is built the other way round:

- **Things happen on their own when they obviously should.** The shopping list follows the plan. A planned meal counts as cooked once its date has passed. A product you buy goes into the pantry.
- **Nothing is mandatory after a meal.** Every question can be ignored. The worst outcome of ignoring one is an extra item to check before you go shopping.
- **When in doubt, the pantry estimates less, never more.** It never decides on its own that something is finished.
- **A tap budget.** A typical week (14 meals, one shopping trip) should cost about 10–15 taps, almost all of them at shopping time.

There is one user and no login. Guests are just a number of people at a meal, with optional names to remember who was there.

## A typical week

| When | What you do | Taps |
|---|---|---|
| Sunday, planning | **Suggest meals** | 1 |
| | "Change" on two suggestions you don't fancy | 2 |
| | **Accept all** | 1 |
| Before shopping | **Check before you go**: about 5 items, one tap each | 5 |
| At the supermarket | **I went shopping**, untick one item you didn't find, **Confirm** | 3 |
| During the week | Feedback cards, questions, ratings | 0 required |
| **Total** | | **≈ 12** |

The end-to-end acceptance test counts these taps on every release. In the final acceptance run, a typical week took 12–14 taps when every question was answered.

<p align="center">
  <img src="images/mobile-today.png" alt="Today screen" width="220">
  <img src="images/mobile-shopping.png" alt="Shopping list" width="220">
  <img src="images/mobile-pantry.png" alt="Pantry" width="220">
</p>

## Recipe book

- **Add recipes** by pasting a link or by writing them. Import reads structured recipe data (schema.org/JSON-LD, WP Recipe Maker and site-specific markup). The result opens in the editor as a preview, and nothing is saved until you confirm. If import fails, you get an empty editor instead.
- **Ingredients and steps are pasted as text.** A tolerant parser reads quantities, units, fractions, ranges, "to taste" and optional lines, and recognises sections (`## Name`, or lines such as "For the sauce:"). A live preview shows which catalogue ingredient each line maps to.
- **Correcting a match takes one tap.** Choose another ingredient, or "none". Your choice becomes an alias that every recipe with the same text reuses. Unrecognised lines are kept: they go on the shopping list with their original text but are not tracked in the pantry.
- **Servings rescale quantities** with sensible rules: linear for most things, rounded up for whole pieces, sub-linear for spices and yeast, unchanged for "to taste". Results are rounded to readable values (337 g → 340 g).
- **Search** works by name and by ingredient. Quick filters are favourites, to try, quick (≤ 30 min), never cooked and category.
- **"To try"** marks a recipe you want to cook soon, and Suggest meals favours it until you cook it.

## Weekly plan and "Suggest meals"

![Weekly plan on desktop](images/desktop-plan.png)

- The plan shows **lunch and dinner for every day**, Monday to Sunday. On the phone it is a vertical list; on a computer it is a 7×2 grid with drag and drop.
- A meal can be a recipe, leftovers, free, eating out or empty. Each meal has people (guests with optional names) and servings.
- **Suggest meals** proposes a recipe for every empty meal from today to Sunday, in one go. Suggestions appear as dashed drafts, with a short reason such as "To try", "You liked it", "Uses the zucchini" or "Craving: fish".
  - **Accept all** turns every draft into a planned meal.
  - **Change** shows the next best recipe for that meal only. It has no lasting effect.
  - Tapping or editing a draft accepts it.
- The ranking considers favourites, ratings, how recently you cooked each recipe, variety across the week, recipe length on weekdays (a penalty, not a ban), recipes to try, **this week's cravings** (tags or free words) and **ingredients to use up**. Ingredients to use up are the ones you add plus, automatically, products expiring within 5 days and fresh produce near the end of its shelf life. By default only first courses, main courses, one-dish meals and "other" are suggested.
- **Repeat a week** copies the meals of one of the last 8 weeks into the empty meals of the current week.
- **Leftovers**: when a meal makes more servings than people, its card offers to put the extra servings on the next free meal.
- **Meals count as cooked silently** once their date passes. If a meal did not happen, one tap on **Skipped** removes it from stats, pantry and feedback cards, and can be undone.

## Shopping list

The shopping list is **always derived**: it is recomputed on every read from the plan, the pantry and your manual items. There is no "generate" or "refresh" button.

- **Horizon**: the recipe meals from today to Sunday that are not yet cooked and not skipped. On Monday the new week starts.
- **Needs**: every recipe line is scaled to the meal's servings, units are normalised, and the lines are summed per ingredient. Optional lines are left out.
- **What goes on the list** depends on what the pantry knows:
  - fresh products: at home → no; finished → **to buy**; uncertain → **Check before you go**;
  - long-life products: enough estimated with good confidence → no; not enough, or low confidence → **Check before you go**; finished (you said so) → **to buy**;
  - a product the pantry has never seen: fresh → to buy; long-life → Check before you go;
  - unrecognised recipe lines → to buy, with their original text;
  - "to taste" lines (salt, oil, pepper) add no quantity and appear only if the pantry says they are finished or uncertain.
- **Always on the list**: staples marked as running low or finished, and items you added by hand.
- **Quantities are indicative** ("Butter · about 20 g", "Basil · 1 bunch", "Eggs · 1 pack of 6"). Tapping an item shows which meals need it and how much.
- **Grouped by aisle**, in the order you choose. Long-press an item to move it to another aisle; the choice is remembered.
- **Ticking** an item moves it to "In the cart" (undoable until the end of the day) and adds it to the pantry with a pre-filled quantity, which you can change.
- **I went shopping** is the usual way to finish. It opens a sheet with everything still to buy, all selected. Untick what you didn't find and confirm: everything else counts as bought.

## Check before you go

A short section at the top of the list holds the items that **might** already be at home but that the app is not sure about. Each item has two answers, one tap each: **I have it** or **To buy**. Your answer realigns the pantry estimate and calibrates it (see below).

**If you don't answer, the item counts as to buy**: it is sent to Bring! and included in "I went shopping". This is the only fixed appointment with the pantry, about a minute before shopping, and the section disappears when it is empty.

During the first week, with an empty pantry, the section is longer (about 15 items with the demo data), because the app does not know what you have yet. From the second week it settles at 4–7 items.

## Pantry estimate

You never have to type what is in the pantry. Mestolo **estimates** quantities from what you bought and what you cooked, and asks only when it is genuinely unsure. All the logic is a set of pure functions in [`backend/app/domain/pantry.py`](../backend/app/domain/pantry.py), covered by scenario tests and property-based tests.

### Inputs

- **Events**: purchases (with or without a quantity), your answers ("I have it", "To buy", "Finished", "Enough", "Running low") and quantities you set by hand.
- **Uses**: each cooked meal uses the recipe's dose scaled to its servings. Skipped, future and leftover meals don't count. Cooking a recipe that is not on the plan counts as an off-plan use.
- **Today**, as sent by your device.

### How the estimate moves

1. **Alignment.** A purchase with a quantity, or one of your answers, sets the starting point. After a purchase, the previous estimate is carried over only if the app was highly confident about it, so errors never survive a restock.
2. **Consumption.** Each use after the alignment subtracts the dose multiplied by a **safety margin**. The margin starts at 1.15 and always stays between 1.0 and 2.0, so the app never assumes you used less than the recipe says. A use without a convertible quantity (for example "to taste") lowers confidence instead of inventing a number.
3. **Calibration.** If you say "finished" while the estimate said there was enough, the margin for that product goes up (×1.10). If you say "I have it" while the estimate was at zero, it goes down (×0.95). It rises faster than it falls.
4. **Confidence fades over time.** Confidence is high for up to 14 days and 4 uses after an alignment, medium up to 35 days, low after that. Without new events it can only go down.
5. **Buying rhythm.** For staples bought regularly (oil, coffee, eggs), the median interval between recent purchases is used to flag them when they are due, which covers use outside recipes.
6. **Fresh produce** without a quantity is "at home" after a purchase. It becomes **uncertain** when its typical shelf life has passed, or when the feedback card of a meal that used it expired without an answer.
7. **Never finished in silence.** "Finished" comes only from an explicit answer. An estimate that reaches zero makes the product *low*, never *finished*.
8. **When in doubt, check.** Between "enough" and "check", the app chooses "check". Between "check" and "buy", it chooses "buy" only after an explicit answer, or when it knows that the planned meals used the product up.

### Guarantees tested on every build

- The estimate never exceeds the aligned quantity minus the exact doses used since then.
- More uncertainty (time passing, an unknown use, an ignored card) never raises the estimate or the confidence.
- More cooked meals never raise the estimate.
- No sequence of events reaches "finished" without a "finished" answer.
- The margin always stays within [1.0, 2.0].
- Marking a cooked meal as skipped never lowers the estimate.

### Pantry screen

The pantry screen has three short tabs: **Fresh** (at home / to check / finished), **Staples** (estimate bar and state) and **Other long-life** (for example "about 1.1 kg"). Tapping a product lets you mark it finished, "I have it" or running low, switch it between staple and fresh, set an expiry date or a rough quantity. **Add** searches the catalogue or reads a barcode.

## Today

The home screen stays short, and empty sections are hidden:

1. **What's cooking today**, with **Cook now**.
2. **Feedback cards** for the meals just cooked: "How was it? 👍 👎", plus the fresh ingredients the meal used, so you can tap the ones that are finished. Details (stars, difficulty, notes) are optional. An unanswered card disappears after 2 days.
3. At most **2 urgent questions** a day about products needed today or tomorrow, or staples that may be running out. Each is answered with one tap (**Enough** / **Running low** / **Finished**) and can be ignored.
4. **Expiring products**, with "Suggest something that uses them".
5. **Staples**, collapsed into one expandable row.

## Cooking mode

<p align="center"><img src="images/mobile-cook.png" alt="Cooking mode" width="240"></p>

Cooking mode is full screen and shows one large step at a time; you move with swipes or keys, section by section. Durations in the text become **timers**: several can run at once, they ring and vibrate, and they survive a reload. The screen stays awake. The ingredients of each step are scaled to the servings.

At the end you see the same feedback card as on the home screen. If you change servings while cooking, the servings you actually cooked become the meal's servings, and the pantry counts what you really used.

## Barcodes and Bring!

- **Barcode** (optional, for products bought outside the list): from the pantry, scan a barcode with the camera. The app looks up the name and package size on [Open Food Facts](https://world.openfoodfacts.org/), matches it to the catalogue and records a purchase with one tap. If the lookup fails or times out, you type the name instead.
- **Bring!** (optional, one way): with `BRING_EMAIL` and `BRING_PASSWORD` set, **Send to Bring!** pushes the items to buy, plus the unanswered checks, to the Bring! list you choose in the settings. Nothing comes back: what you tick in Bring! does not update Mestolo, so use **I went shopping** when you get home. Sending is best effort: an error shows a clear message and the list keeps working. Bring! has no public API, so this relies on the unofficial `bring-api` library.

## Without a network

Mestolo is meant for home use on your LAN; at the supermarket you use Bring! or the list you loaded last. The app is installable on Android but keeps **no offline data or sync queue**. Without a network, the last loaded shopping list stays visible in read-only mode with a banner, and every edit is disabled until the connection returns.

## Product decisions you can change

Every product rule that is a matter of taste is a single constant in the backend's domain code, so changing it is a one-line edit:

| Rule | Default | Where |
|---|---|---|
| Days before expiry that count as "expiring soon" | 5 | `EXPIRY_SOON_DAYS` in `app/domain/pantry.py` |
| Recipe categories | starter, first course, main course, one-dish meal, side dish, dessert, other | `RECIPE_CATEGORIES` in `app/domain/recipes.py` (plus translations) |
| Categories that Suggest meals proposes | first course, main course, one-dish meal, other | `PROPOSABLE_CATEGORIES` in `app/domain/proposals.py` |
| A never-seen product needed by the plan | fresh → to buy; long-life → check | `UNSEEN_RULE` in `app/domain/shopping.py` |
| An unrecognised line already bought | at home until a meal uses it, then check | `UNRECOGNIZED_RULE` in `app/domain/shopping.py` |
| "To taste" uses and pantry confidence | count as a use without lowering confidence | `TO_TASTE_USE_LOWERS_CONFIDENCE` in `app/domain/pantry.py` |
| Fresh produce "near the end" of its shelf life | last 2 days | `FRESH_NEAR_END_DAYS` in `app/domain/pantry.py` |
| Days a staple question stays quiet after "Enough" | 7 | `RHYTHM_QUESTION_PAUSE_DAYS` in `app/domain/pantry.py` |
| Shortage caused only by counted meals | to buy, not check | `COUNTED_SHORTAGE_RULE`, `SHORTAGE_WITH_LOWERING_DOUBT_RULE` in `app/domain/pantry.py` |
| Servings changed in cooking mode | become the meal's servings | `COOKED_PORTIONS_RULE` in `app/domain/cooking.py` |
| Recipe edited after cooking | past meals keep the old recipe | `DONE_MEAL_DOSE_RULE` in `app/domain/pantry.py` |
| Bulk "I went shopping" | enabled | `BULK_PURCHASE_ENABLED` in `app/domain/shopping.py` |

The reasoning behind each one is in [`PIANO.md`](../PIANO.md) §0 (decisions D1–D17).
