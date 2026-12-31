
# 📜 Changelog



## 🚀 v4.22.3 (2026-12-31)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **stock**: refresh SR batch current_qty and add v4.22.3 batch patches
      
      
    

  


---


## 🚀 v4.22.2 (2026-12-27)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **pda**: backfill pda stock role with tiered operator desk isolation
      
      
    

  


---


## 🚀 v4.22.1 (2026-12-27)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **stock**: add idempotent patch to restore missing stock labels
      
      
    
      
      
        
- **stock**: protect draft labels and resolve multi-warehouse reco ping-pong
      
      
    

  


---


## 🚀 v4.22.0 (2026-12-26)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **stock**: avoid negative valuation rate errors in bulk stock reco
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **pda**: auto-split multi-warehouse batches into sibling box on transfer
      
      
    

  


---


## 🚀 v4.21.0 (2026-12-25)





  

    
    
    

### 🔧 Features

    
      
      
        
- **stock**: add non-valid label filter to Stock Reconciliation dashboard
      
      
    

  


---


## 🚀 v4.20.2 (2026-12-24)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **stock**: align labeling order with SR sheet and improve readability
      
      
    

  


---


## 🚀 v4.20.1 (2026-12-23)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **stock**: send bulk draft SR labels in single ordered job
      
      
    

  


---


## 🚀 v4.20.0 (2026-12-23)





  

    
    
    

### 🔧 Features

    
      
      
        
- **stock**: add bulk draft label print action to Stock Reconciliation list
      
      
    
      
      
        
- **stock**: add ordered bulk draft Stock Reconciliation label printing
      
      
    

  


---


## 🚀 v4.19.0 (2026-12-21)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **pda**: return 302 HTTPException redirect in before_request PIN guard
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **stock**: use Stock Transfer zebra template and add visual templates seed patch
      
      
    
      
      
        
- **stock**: use Stock Reconciliation zebra template with document source reference
      
      
    
      
      
        
- **stock**: integrate Purchase Receipt zebra template and dynamic Stock Entry template link
      
      
    

  

  

    
    
    

### 🔧 Testing

    
      
      
        
- **stock**: align label template and relabeling tests with visual templates
      
      
    

  


---


## 🚀 v4.18.1 (2026-12-18)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **pda**: isolate vitest in frontend/ to prevent duplicate vue
      
      
    
      
      
        
- **tests**: guard before_tests against mutating real-company sites
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **stock**: centralize label printing, batch dispatch, and timeouts
      
      
    

  


---


## 🚀 v4.18.0 (2026-12-18)





  

    
    
    

### 🔧 Features

    
      
      
        
- **stock**: chunk batch label print jobs and bulk update metrics
      
      
    
      
      
        
- **pda**: add box label reprint module with bulk printing
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **pda**: remove 100-box cap on bulk label reprint
      
      
    

  

  

    
    
    

### 🔧 Testing

    
      
      
        
- **shopfloor**: default rework test stock receipts to previous day
      
      
    

  


---


## 🚀 v4.17.0 (2026-12-17)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **calisma-karti**: align quality permissions and refresh defaults
      
      
    

  

  

    
    
    

### 🔧 Documentation

    
      
      
        
- **calisma-karti**: document room-scoped realtime and add translations
      
      
    
      
      
        
- **calisma-karti**: add realtime rooms design spec and plan
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **shopfloor**: show customer packaging qty in operations card
      
      
    
      
      
        
- **shopfloor**: add role-based work order cancel and delete flows
      
      
    
      
      
        
- **core**: expose calisma karti realtime config in boot session
      
      
    

  

  

    
    
    

### 🔧 Performance improvements

    
      
      
        
- **view-calisma-karti**: use native doc room and silent refresh
      
      
    
      
      
        
- **list-calisma-cards**: add room-scoped route-aware silent refresh
      
      
    
      
      
        
- **calisma-karti**: target realtime events to native frappe rooms
      
      
    

  

  

    
    
    

### 🔧 Testing

    
      
      
        
- **calisma-karti**: isolate realtime unit test doc and runtime mocks
      
      
    

  


---


## 🚀 v4.16.0 (2026-12-16)





  

    
    
    

### 🔧 Documentation

    
      
      
        
- **shopfloor**: document rework module and add tr/en/de translations
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **frontend**: add Shopfloor Hub rework modal, badges, and filters
      
      
    
      
      
        
- **mrp**: exclude WIP rework from capacity and add rework filters
      
      
    
      
      
        
- **shopfloor**: add rework services, 7A accounting, and WIP report
      
      
    
      
      
        
- **shopfloor**: add rework schema, master data, and WO lifecycle
      
      
    

  


---


## 🚀 v4.15.1 (2026-12-15)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **accounting**: guard Stock Entry, DN, SI returns and backfill
      
      
    

  

  

    
    
    

### 🔧 Continuous integration

    
      
      
        
- remove per-repo deploy workflow in favor of centralized .github-private deploy
      
      
    

  


---


## 🚀 v4.15.0 (2026-12-11)





  

    
    
    

### 🔧 Features

    
      
      
        
- **pda**: add revocable PDA device registry and PIN session isolation
      
      
    

  


---


## 🚀 v4.14.2 (2026-12-11)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **docs**: exclude superpowers from Pages build
      
      
    

  


---


## 🚀 v4.14.1 (2026-12-10)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **pda**: filter PIN lock screen to operators with configured PIN
      
      
    
      
      
        
- **pda**: handle iOS PWA safe-area insets and integrated dark topbar
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- **deps**: upgrade vitest and vue test dependencies
      
      
    

  

  

    
    
    

### 🔧 Documentation

    
      
      
        
- **security**: add GitHub Security Advisory policy
      
      
    
      
      
        
- **calisma-karti**: add role-based illustrated training guides and pdfs
      
      
    
      
      
        
- **pda**: add illustrated training guide and a4 pdf booklet
      
      
    

  


---


## 🚀 v4.14.0 (2026-12-05)





  

    
    
    

### 🔧 Features

    
      
      
        
- **pda**: add multi-box rack transfer and enhance stock lookup
      
      
    

  


---


## 🚀 v4.13.0 (2026-12-04)





  

    
    
    

### 🔧 Features

    
      
      
        
- **pda**: add installable pwa icons, service worker and offline screen
      
      
    
      
      
        
- **pda**: overhaul picking ux with fifo override audit and skip rbac
      
      
    
      
      
        
- **pda**: add settings menu with pin, zebra printer and live locale
      
      
    
      
      
        
- **pda**: add standalone warehouse hub, subbar and package merge
      
      
    
      
      
        
- **line-replenishment**: implement central replenishment hub and pda
      
      
    
      
      
        
- **shopfloor**: add inter-line lifo transfers and 110 supply return
      
      
    

  


---


## 🚀 v4.12.1 (2026-12-04)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **stock**: prompt for ETA before starting import on PR
      
      
    

  

  

    
    
    

### 🔧 Documentation

    
      
      
        
- **stock**: append department confirmation checklist to design spec
      
      
    
      
      
        
- **stock**: add import cost file and landed cost design spec
      
      
    

  


---


## 🚀 v4.12.0 (2026-12-03)





  

    
    
    

### 🔧 Features

    
      
      
        
- **stock**: sync transit report workflow, UI and role pricing
      
      
    

  


---


## 🚀 v4.11.0 (2026-12-02)





  

    
    
    

### 🔧 Features

    
      
      
        
- **stock**: enhance purchase receipt workflow, customs authorization and transit tracking
      
      
    
      
      
        
- **agents**: update subagent guidelines and backend service restart protocol
      
      
    

  

  

    
    
    

### 🔧 Testing

    
      
      
        
- **stock**: seed customs role and isolate workflow test users
      
      
    
      
      
        
- **mrp**: use translation helper for mrp_analysis label assertions
      
      
    

  


---


## 🚀 v4.10.2 (2026-12-01)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **calisma-karti**: sync job card time logs with confirmed qty
      
      
    
      
      
        
- **shopfloor**: prevent finalized op catchup and align short-close backflush
      
      
    

  

  

    
    
    

### 🔧 Testing

    
      
      
        
- **shopfloor**: fix CI custom fields, precision, and locale assertions
      
      
    

  


---


## 🚀 v4.10.1 (2026-11-30)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **manufacturing**: fix skip_transfer work order and job card status
      
      
    

  


---


## 🚀 v4.10.0 (2026-11-30)





  

    
    
    

### 🔧 Features

    
      
      
        
- **core**: override Item autoname for dynamic group coding
      
      
    
      
      
        
- **quality**: add KTA Crimp Press Log doctype
      
      
    

  


---


## 🚀 v4.9.0 (2026-11-29)





  

    
    
    

### 🔧 Features

    
      
      
        
- **stock-reco**: add vue3 relabeling hub, draft labeling and rollback
      
      
    
      
      
        
- **kta_stock**: add core package split and relabeling engine
      
      
    

  

  

    
    
    

### 🔧 Testing

    
      
      
        
- **stock-reco**: enable delete_linked_ledger_entries in override test
      
      
    

  


---


## 🚀 v4.8.0 (2026-11-29)





  

    
    
    

### 🔧 Chores

    
      
      
        
- remove unused legacy frontend boilerplate
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **shopfloor**: move WIP valuation report into Shopfloor Hub SPA
      
      
    

  

  

    
    
    

### 🔧 Testing

    
      
      
        
- **shopfloor**: use assertGreaterEqual in WIP valuation report tests
      
      
    

  


---


## 🚀 v4.7.0 (2026-11-28)





  

    
    
    

### 🔧 Chores

    
      
      
        
- **shopfloor**: add dynamic WIP discrepancy reconciliation patch
      
      
    
      
      
        
- **accounting**: add master defaults, 2026 patches, and WIP docs
      
      
    

  

  

    
    
    

### 🔧 Continuous integration

    
      
      
        
- **deploy**: stash local bench changes and force checkout on deploy
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **shopfloor**: add KTA WIP Valuation Report with tree breakdown
      
      
    
      
      
        
- **shopfloor**: add WIP consumption accounting and SLE-exact costing
      
      
    

  


---


## 🚀 v4.6.0 (2026-11-25)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **mrp**: isolate manufacture auto-reorder logic and clean stale drafts
      
      
    
      
      
        
- **calisma-karti**: return empty list when no allowed hammadde found
      
      
    
      
      
        
- **calisma-karti**: prevent duplicate stock entry creation for finalized scrap rows
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **shopfloor**: add bulk confirmation reversal tab and clean roles
      
      
    
      
      
        
- **shopfloor**: add reports hub with completion and shortage reports
      
      
    
      
      
        
- **shopfloor**: add work order print button and template selector
      
      
    

  


---


## 🚀 v4.5.3 (2026-11-23)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **shopfloor**: fix milestone target qty and batch-aware staging checks
      
      
    

  


---


## 🚀 v4.5.2 (2026-11-23)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **shopfloor**: support multi/partial manufacture consumption costing
      
      
    

  

  

    
    
    

### 🔧 Documentation

    
      
      
        
- **shopfloor**: document partial manufacture consumption costing
      
      
    

  

  

    
    
    

### 🔧 Testing

    
      
      
        
- **shopfloor**: disable capacity planning in costing e2e tests
      
      
    

  


---


## 🚀 v4.5.1 (2026-11-20)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **calisma-karti**: restore missing public api facade exports
      
      
    

  


---


## 🚀 v4.5.0 (2026-11-20)





  

    
    
    

### 🔧 Features

    
      
      
        
- **shopfloor**: add work cards view and fiscal year completed filter
      
      
    
      
      
        
- **calisma-karti**: add work card analytics and reconciliation service
      
      
    
      
      
        
- **shopfloor**: implement shopfloor hub cockpit, work orders and confirmation engine
      
      
    

  


---


## 🚀 v4.4.1 (2026-11-17)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **stock**: support posting_datetime schema in SABB bundle update and patch
      
      
    
      
      
        
- **stock**: backfill missing posting datetime on existing bundles via migration patch
      
      
    
      
      
        
- **stock**: propagate posting datetime to split serial and batch bundles
      
      
    

  


---


## 🚀 v4.4.0 (2026-11-16)





  

    
    
    

### 🔧 Features

    
      
      
        
- **agents**: mandate full light and dark theme compliance for frontend subagent
      
      
    
      
      
        
- **agents**: implement specialist subagent architecture and coordinator protocol
      
      
    

  


---


## 🚀 v4.3.0 (2026-11-15)





  

    
    
    

### 🔧 Documentation

    
      
      
        
- **test**: add design spec and plan for modular test architecture
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **calisma-karti**: add shift capacity and auto-close toggle controls
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **tests**: modularize test suites and stabilize ci tests
      
      
    

  


---


## 🚀 v4.2.0 (2026-11-15)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **docker**: switch default container user back to root for actions runner
      
      
    
      
      
        
- **docker**: resolve uv dependency conflict during image build
      
      
    

  

  

    
    
    

### 🔧 Continuous integration

    
      
      
        
- **docker**: add branch and pr trigger to docker base image build
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **ci**: add pre-built docker base image workflow and speed up ci
      
      
    

  


---


## 🚀 v4.1.0 (2026-11-15)





  

    
    
    

### 🔧 Documentation

    
      
      
        
- **mrp**: add spec, plan, pr template and confidentiality rules
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **mrp**: add uom column and group subtotal rows by uom
      
      
    
      
      
        
- **mrp**: add reservations, pricing, filters and rolling period
      
      
    

  


---


## 🚀 v4.0.0 (2026-11-12)





  

    
    
    

### 🔧 Continuous integration

    
      
      
        
- **tests**: fix container networking, dns resolution and seed test fixtures
      
      
    

  

  

    
    
    

### 🔧 Documentation

    
      
      
        
- **tooling**: update architecture spec and Faz 2 implementation plan
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **calisma-karti**: implement injection mold master data and 320px mobile UI
      
      
    
      
      
        
- **calisma-karti**: overhaul sub-op qc flow, injection mold tracking and UI architecture
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **calisma-karti**: standardize hurda dialog architecture and remove custom modal
      
      
    

  


---


## 🚀 v3.0.2 (2026-11-03)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **stock**: remove mandatory customer packaging qty and reset invalid quantities
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- clean up IDE configurations and refine gitignore patterns
      
      
    
      
      
        
- update publisher and copyright to KTA Endüstri Sistemleri
      
      
    

  


---


## 🚀 v3.0.1 (2026-11-03)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **stock**: add manual delivery note field for packaging dispatch
      
      
    

  


---


## 🚀 v3.0.0 (2026-11-02)





  

    
    
    

### 🔧 Features

    
      
      
        
- **mrp**: implement multi-pass capacity planning and dynamic mr assignment workflow
      
      
    

  


---


## 🚀 v2.11.2 (2026-11-02)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **calisma-karti**: translate static labels and measurement options
      
      
    

  


---


## 🚀 v2.11.1 (2026-10-30)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **stock**: fix returnable packaging receipt balance validation on cancel
      
      
    

  


---


## 🚀 v2.11.0 (2026-10-28)





  

    
    
    

### 🔧 Features

    
      
      
        
- **qc**: display quality inspection template attachments in modal
      
      
    
      
      
        
- **calisma-karti**: display start time on info view if started
      
      
    

  


---


## 🚀 v2.10.1 (2026-10-27)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **ci**: fix multiline string syntax in pyproject.toml
      
      
    

  

  

    
    
    

### 🔧 Continuous integration

    
      
      
        
- **tests**: skip CI on semantic-release and ignore doc changes
      
      
    

  


---


## 🚀 v2.10.0 (2026-10-27)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **stock**: remove explicit commit=True from db_set in purchase receipt
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **fixtures**: add item naming rules and work order skip transfer default
      
      
    
      
      
        
- **stock**: set item price reference from customer custom code
      
      
    
      
      
        
- **website**: secure /docs routes and update css bundle path
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.10.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.9.0 (2026-10-27)





  

    
    
    

### 🔧 Continuous integration

    
      
      
        
- **deploy**: schedule weekly deployment and add maintenance mode handling
      
      
    
      
      
        
- **deploy**: add production release deploy workflow and tie release to CI
      
      
    

  

  

    
    
    

### 🔧 Documentation

    
      
      
        
- add documentation for production and MRP processes
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **kta_stock**: add returnable packaging validations and balance report
      
      
    
      
      
        
- **stock**: add returnable packaging receipt and documentation
      
      
    
      
      
        
- **stock**: add transit warehouse and manufactured items reports with docs
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.9.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.8.1 (2026-08-13)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **kta_calisma_karti**: handle multi-material & auto-fill terminal for non-cable ops
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **kta_calisma_karti**: match exact crimp specs & restrict cable autofill
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.8.1

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.8.0 (2026-08-07)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **stock**: resolve batch and label deletion issues on manufacture stock entry cancel and trash
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **calisma_karti**: update operator net time charts
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.8.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.7.0 (2026-07-28)





  

    
    
    

### 🔧 Features

    
      
      
        
- **kta_calisma_karti**: add production department filter pills for operators
      
      
    
      
      
        
- **report**: add dynamic cols and scrap rate to raw material analysis
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.7.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.6.3 (2026-07-22)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **kta_calisma_karti**: prevent gettext shadowing in jinja template
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.6.3

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.6.2 (2026-07-21)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **ui**: decouple operation quantity and consumption amount in single screen
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.6.2

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.6.1 (2026-07-21)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **test**: clear request cache to prevent batch requirement validation error in tests
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **kta_mrp**: revamp periodic sales order report ui and logic
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.6.1

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.6.0 (2026-07-20)





  

    
    
    

### 🔧 Features

    
      
      
        
- add Toplam Fiyat column to periodic sales orders
      
      
    
      
      
        
- periodic sales order pending EUR conversion
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.6.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.5.1 (2026-07-16)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **kta_stock**: resolve Purchase Receipt batch bundle creation errors in v15
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.5.1

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.5.0 (2026-07-16)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **kta_stock**: add work_order field to KTA Stock Label and update label data mapping
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **ui**: dynamic consumption validation and conditional parça boyu field for alt operasyon
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.5.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.4.0 (2026-07-14)





  

    
    
    

### 🔧 Features

    
      
      
        
- **core**: add custom Item script to remove item_group link filters
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.4.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.3.1 (2026-07-13)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **tests**: resolve CI test leak causing PR submit failure
      
      
    
      
      
        
- krimp form updates, qc fixes and cascade cancel
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.3.1

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.3.0 (2026-07-12)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **tests**: use get() for alt_op status and create op configs in setUp
      
      
    
      
      
        
- **tests**: resolve missing custom fields and employee mock for CI
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **kta_calisma_karti**: overhaul crimp UI, sub-op QC, tags, sync, and related docs
      
      
    
      
      
        
- **kta_mrp**: add price selection criteria filter to MRP analysis report
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **tests**: optimize calisma_karti, localize QC, and add time log test
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.3.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.2.0 (2026-07-05)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **alt_operasyon**: bypass permission error when fetching item uom
      
      
    
      
      
        
- **job_card**: distribute completed quantities on already submitted job cards
      
      
    
      
      
        
- **print**: resolve translation interpolation in print protocols
      
      
    
      
      
        
- **job_card**: add overrides for document permissions and job card sequence validation
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **job_card**: add mass protocol printing from job card
      
      
    
      
      
        
- **alt_operasyon**: add item uom fetching and tracking
      
      
    
      
      
        
- **report**: add is emri hammadde tuketim raporu
      
      
    
      
      
        
- **calisma_karti**: coklu hammadde destegi ve dinamik form eklendi
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **calisma_karti**: split prompts.ts into smaller modular files and fix single material UI
      
      
    
      
      
        
- comment out Job Card on_update hook in hooks.py
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.2.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.1.4 (2026-07-04)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **permissions**: bypass standard document permission errors for operators during backend sync operations
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.1.4

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.1.3 (2026-07-04)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **job-card**: bypass sequence validation in sync mode and fix capacity override mechanism
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.1.3

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.1.2 (2026-07-04)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **test**: match time log by employee in CI
      
      
    
      
      
        
- **job-card**: use get() for custom field to prevent AttributeError in CI
      
      
    
      
      
        
- **job-card**: bypass sequence validation and capacity overlap during sync
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.1.2

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.1.1 (2026-07-03)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **quality**: allow acceptance criteria value with numeric parameter in templates and readings
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.1.1

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.1.0 (2026-07-02)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **kta_stock**: allow do_not_split printing when split_qty is 0
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- add multi-language support by internationalizing user-facing UI strings and adding localization files
      
      
    
      
      
        
- **kta_calisma_karti**: implement localization for UI components and update translation files
      
      
    
      
      
        
- **kta_stock**: grant create access on KTA Stock Label for Stock User role
      
      
    
      
      
        
- **erpnextkta**: add turkish translations for core doctypes
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **kta_calisma_karti**: 🎨 revamp auto-paused modal UI, fix transition logic, and update docs
      
      
    
      
      
        
- **kta_calisma_karti & kta_maintenance**: enhance breakdown lifecycle, rollback logic, and i18n support
      
      
    
      
      
        
- **kta_stock**: add Aylik Hammadde Stok Analizi and Detayli Stok Hareket Analizi reports
      
      
    
      
      
        
- **kta_calisma_karti & job card**: implement synchronized time logging between Calisma Karti and Job Card with configurable sync modes and historical data patch.
      
      
    
      
      
        
- **kta_stock**: add database patch to remove Stock Entry custom fields
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **kta_calisma_karti & kta_stock**: overhaul work card ui, breakdown lifecycle, automated labeling, stock reports, job card sync, and crimp flow
      
      
    
      
      
        
- **kta_calisma_karti**: replace global declaration with explicit translation function wrapper across components
      
      
    
      
      
        
- align codebase with standards and fix label printing sync issues
      
      
    
      
      
        
- **kta_calisma_karti**: change qc crimp workflow to terminal-first selection and make cable field optional
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.1.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v2.0.0 (2026-06-27)





  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **kta_stock**: migrate Zebra logic to kta_system_utils and unify Stock Labels 
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 2.0.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v1.12.0 (2026-05-22)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **kta_calisma_karti**: permissions duplicate problem solved
      
      
    
      
      
        
- **kta_calisma_karti**: added removed custom fields
      
      
    
      
      
        
- auto-populate work order and production details from Job Card in calisma_karti doctype
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- pin payments app to version-15 branch in CI tests
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **kta_calisma_karti**: add Enjeksiyon Ölçümleri to kta_calisma_karti module including new doctypes, API implementations, and UI components
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- remove all custom fields from Calisma Karti doctype configuration
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.12.0

Automatically generated by python-semantic-release
      
    
      
      
- feat(kta_calisma_karti):injection-process-form-for-calisma-karti
      
    

  


---


## 🚀 v1.11.0 (2026-05-16)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- set submittable permissions for alt operation doctypes.
      
      
    
      
      
        
- **ci**: add tzdata to fix ZoneInfoNotFoundError in CI
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- remove obsolete shift calculation and bulk fix utility scripts
      
      
    

  

  

    
    
    

### 🔧 Documentation

    
      
      
        
- create memory bank for MRP optimization
      
      
    
      
      
        
- update memory bank and translate to Turkish
      
      
    
      
      
        
- update memory bank documentation for Krimp Measurement module, QC rejection workflow, and operation permissions
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- add Krimp Ölçümleri table to Calisma Karti with auto-populated operator and measurement date fields.
      
      
    
      
      
        
- implement krimp measurement CRUD operations with backend API and frontend component integration
      
      
    
      
      
        
- implement krimp measurement validation and search functionality with cross-section normalization
      
      
    
      
      
        
- enhance Krimp section with MeasureGauge component, clone functionality, printing, and extended operation visibility settings
      
      
    
      
      
        
- modularize and modernize erpnextkta reports
      
      
    
      
      
        
- **capacity**: implement shared group capacity, hybrid balancing and linear ramp-up
      
      
    
      
      
        
- **reports**: synchronize balancing and ramp-up filters across planning reports
      
      
    
      
      
        
- **mr**: implement MOQ rounding and fix capacity integration
      
      
    
      
      
        
- **mr**: sync MOQ and Packing logic with Item Price data source
      
      
    
      
      
        
- implement Production Command Center with Stock Evolution and WIP integration
      
      
    
      
      
        
- **qc**: implement automated card finalization on rejection
      
      
    
      
      
        
- implement modular report overrides for BOM Stock Report
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- reorder IdcSection component to follow KrimpSection in KaliteView
      
      
    
      
      
        
- optimize capacity fetching and planning logic across reports
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.11.0

Automatically generated by python-semantic-release
      
    
      
      
- feat/crimp-measurements-form-for-calisma karti
      
    

  


---


## 🚀 v1.10.0 (2026-05-05)





  

    
    
    

### 🔧 Features

    
      
      
        
- **mrp_analysis**: add custom date range filter option
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.10.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v1.9.2 (2026-04-28)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- robust calisma karti submission and QI sync race condition
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.9.2

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v1.9.1 (2026-04-27)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **calisma_karti**: remove tamamlanan_miktar requirement, enforce alt_operasyon
      
      
    
      
      
        
- **calisma_karti**: remove tamamlanan_miktar requirement, enforce alt_operasyon
      
      
    

  

  

    
    
    

### 🔧 Testing

    
      
      
        
- fix test data isolation across test operators in test_api
      
      
    
      
      
        
- add mock alt_operasyon before finishing in test_bitis_submits_successfully
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.9.1

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v1.9.0 (2026-04-25)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **kta-calisma-karti**: fix shift window calculation in calisma_karti.py
      
      
    
      
      
        
- **kta-calisma-karti**: work card net working time calculation logic
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- add shift crossing analysis and bulk recalculation scripts for work cards and dashboard date select
      
      
    
      
      
        
- test_masasi_dogrulama_kaydi doctype moved to kta_quality module
      
      
    
      
      
        
- move BaglantiNoktasiSatiri and DegerlendirmeKriteri doctypes to kta_quality module
      
      
    
      
      
        
- move kta_krimp_yukseklik_parametreleri doctype to kta_quality module
      
      
    
      
      
        
- rename kta_krimp_book field to izokrimp_yuksekligi
      
      
    
      
      
        
- add shift crossing analysis and bulk recalculation scripts for work cards and dashboard date select
      
      
    

  

  

    
    
    

### 🔧 Documentation

    
      
      
        
- update memory-bank with frontend safeguards and vitest testing architecture
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- implement backend submission validation and permission updates
      
      
    
      
      
        
- implement frontend safeguards and comprehensive vitest suite
      
      
    
      
      
        
- implement automated calendar event synchronization for asset maintenance and add custom fields for maintenance tracking
      
      
    
      
      
        
- modular downtime reasons(kta-calisma-karti) and quality improvments (kta-quality)
      
      
    
      
      
        
- **downtime**: modularize downtime reasons and remove unused UI fields
      
      
    
      
      
        
- **kta_quality**: kta_quality module added
      
      
    
      
      
        
- implement Krimp Book and Quality Settings doctypes with import script
      
      
    
      
      
        
- **quality**: improve Test Masasi Dogrulama Kaydi functionality
      
      
    
      
      
        
- **downtime**: implement dynamic downtime reasons and system categorization
      
      
    
      
      
        
- add custom_calisma_karti field to Quality Inspection for unambiguous linkage and update logic to prioritize it
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- standardize weekly date formatting across all MRP reports and PP reports
      
      
    
      
      
        
- standardize weekly date formatting across all MRP reports to YYYY-Www format
      
      
    
      
      
        
- update module name to kta_quality for Baglanti Noktasi Satiri and Degerlendirme Kriteri doctypes
      
      
    
      
      
        
- replace hardcoded BOSCH customer check with dynamic DocType for selling exchange rate
      
      
    
      
      
        
- standardize weekly date formatting across all MRP reports and PP reports
      
      
    
      
      
        
- standardize weekly date formatting across all MRP reports to YYYY-Www format
      
      
    

  

  

    
    
    

### 🔧 Testing

    
      
      
        
- **kta-calisma-karti**: modularize and expand test suite
      
      
    
      
      
        
- fix LinkValidationError by standardizing naming and adding seeding
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.9.0

Automatically generated by python-semantic-release
      
    
      
      
- 1.8.0

Automatically generated by python-semantic-release
      
    
      
      
- 1.7.0

Automatically generated by python-semantic-release
      
    
      
      
- 1.6.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v1.8.0 (2026-04-20)





  

    
    
    

### 🔧 Features

    
      
      
        
- implement automated calendar event synchronization for asset maintenance and add custom fields for maintenance tracking
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.8.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v1.7.0 (2026-04-19)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **kta-calisma-karti**: fix shift window calculation in calisma_karti.py
      
      
    
      
      
        
- **kta-calisma-karti**: work card net working time calculation logic
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- test_masasi_dogrulama_kaydi doctype moved to kta_quality module
      
      
    
      
      
        
- move BaglantiNoktasiSatiri and DegerlendirmeKriteri doctypes to kta_quality module
      
      
    
      
      
        
- move kta_krimp_yukseklik_parametreleri doctype to kta_quality module
      
      
    
      
      
        
- rename kta_krimp_book field to izokrimp_yuksekligi
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- modular downtime reasons(kta-calisma-karti) and quality improvments (kta-quality)
      
      
    
      
      
        
- **downtime**: modularize downtime reasons and remove unused UI fields
      
      
    
      
      
        
- **kta_quality**: kta_quality module added
      
      
    
      
      
        
- implement Krimp Book and Quality Settings doctypes with import script
      
      
    
      
      
        
- **quality**: improve Test Masasi Dogrulama Kaydi functionality
      
      
    
      
      
        
- **downtime**: implement dynamic downtime reasons and system categorization
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- update module name to kta_quality for Baglanti Noktasi Satiri and Degerlendirme Kriteri doctypes
      
      
    
      
      
        
- replace hardcoded BOSCH customer check with dynamic DocType for selling exchange rate
      
      
    

  

  

    
    
    

### 🔧 Testing

    
      
      
        
- **kta-calisma-karti**: modularize and expand test suite
      
      
    
      
      
        
- fix LinkValidationError by standardizing naming and adding seeding
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.7.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v1.6.0 (2026-04-12)





  

    
    
    

### 🔧 Features

    
      
      
        
- add custom_calisma_karti field to Quality Inspection for unambiguous linkage and update logic to prioritize it
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.6.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v1.5.0 (2026-04-09)





  

    
    
    

### 🔧 Features

    
      
      
        
- mrp analysis
      
      
    
      
      
        
- add MRP Analysis report to visualize material consumption by customer group and stock levels
      
      
    
      
      
        
- add mrp_analysis report to track material consumption by customer group and stock levels
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.5.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v1.4.3 (2026-04-06)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **purchase_order**: duplicate/amend işlemlerinde fiyat listesi para birimi güncellemesi
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- modularize price list currency logic in client script and remove redundant save operation in shift boundary patch
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.4.3

Automatically generated by python-semantic-release
      
    
      
      
- Revert "refactor: modularize price list currency logic in client script and remove redundant save operation in shift boundary patch"

This reverts commit 7eea0e239e6f59bf4aaacd2aef1022df20fd1cee.
      
    

  


---


## 🚀 v1.4.2 (2026-04-06)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- restrict duplicate validation to changed fields to prevent blocking existing records
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.4.2

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v1.4.1 (2026-04-04)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **kta_calisma_karti**: implement duplicate quality document validation and restructure Calisma Karti form layout
      
      
    
      
      
        
- update net duration calculation logic and apply patch to recalibrate existing work card records
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.4.1

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v1.4.0 (2026-04-03)





  

    
    
    

### 🔧 Features

    
      
      
        
- add MRP Analysis report to visualize material consumption by customer group and stock levels
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **kta_calisma_karti**: move is_work_order_within_tolerance to helpers and update Work Order status validation logic
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.4.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v1.3.0 (2026-04-01)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **kta_calisma_karti**: move patches to v1_2_0 and add net duration correction patch
      
      
    
      
      
        
- **kta_calisma_karti**: calculate net duration based on shift capacity minus pauses
      
      
    
      
      
        
- **kta_calisma_karti_ui**: restore missing 'Devam Et' button by fixing showResume variable destructing in App.vue and strictly mapping paused state from backend durum
      
      
    
      
      
        
- **kta_calisma_karti**: make quality_inspection field editable by authorities (permlevel 1) instead of read_only
      
      
    
      
      
        
- **kta_calisma_karti**: shift boundary time causing 430min limit bypass
      
      
    

  

  

    
    
    

### 🔧 Documentation

    
      
      
        
- **memory-bank**: update progress, active context and patterns for duration logic overhaul
      
      
    
      
      
        
- correct the rule regarding card start and finish logic based on qc and sub-operations
      
      
    
      
      
        
- add comprehensive settings parameters to the user guide
      
      
    
      
      
        
- update readme and user guide with dynamic admin roles configuration
      
      
    
      
      
        
- **memory-bank**: update security audit patterns and progress
      
      
    
      
      
        
- **memory-bank**: progress file updated
      
      
    
      
      
        
- **memory-bank**: update memory-bank files
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **kta_calisma_karti_ui**: add loading indicator to quality toggle buttons
      
      
    
      
      
        
- **ui**: prevent vue state leakage and restrict action buttons by status and configured admin roles
      
      
    
      
      
        
- **kta_calisma_karti**: implement pessimistic locking and dynamic admin roles configuration
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.3.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v1.2.0 (2026-03-31)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **kta_calisma_karti**: kta-dashboard-metrics
      
      
    
      
      
        
- **kta_calisma_karti**: enable MultiSelectList and update dashboard charts with 1-day filter and improved data processing
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **kta_calisma_karti**: add daily completed work card count number card to dashboard
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.2.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v1.1.0 (2026-03-30)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **kta_calisma_karti**: quality debounce and auto close function
      
      
    
      
      
        
- **permissions**: uom permission added to calisma karti yoneticisi and calisma karti kullanicisi
      
      
    
      
      
        
- **permissions**: KTA Calisma Karti Settings permission added to calisma karti yoneticisi and calisma karti kullanicisi
      
      
    
      
      
        
- **tasks**: prevent premature auto-close of cards during shift transition
      
      
    
      
      
        
- **permissions**: calisma karti submit, delete permission added to calisma karti yoneticisi and calisma karti kullanicisi
      
      
    
      
      
        
- **permissions**: add if_owner permission to KTA Çalışma Kartı Kullanıcısı role in setup.py
      
      
    
      
      
        
- **permissions**: add read-only permission for KTA Çalışma Kartı Kullanıcısı role
      
      
    
      
      
        
- **permissions**: remove redundant permission entry and clean up attributes for Calisma Karti role
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- implement configurable throttled real-time updates with pending notification UI for list and detail views
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.1.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v1.0.0 (2026-03-29)





  

    
    
    

### 🔧 Features

    
      
      
        
- modernize UI/UX and migrate to Draft-First architecture
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 1.0.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.20.1 (2026-03-29)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- purchase receipt rate update
      
      
    
      
      
        
- posting_date değişikliğinde frontend kur/fiyat zincirini engelle
      
      
    
      
      
        
- override controller cscript method, not just form handler
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.20.1

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.20.0 (2026-03-12)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- stock balance svd correction
      
      
    
      
      
        
- correct stock_value_difference for foreign currency PRs and add SLE balance fix script
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- Add item rate deviation validation for Purchase Receipts and remove the stock value difference fix script.
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.20.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.19.0 (2026-03-05)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **batch-split**: allow batch splitting on Return Purchase Receipts by checking outward batch entries
      
      
    
      
      
        
- **quality-inspection**: prevent zebra printer errors from rolling back batch splitting
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- Implement reliable incoming rate determination and ensure accurate batch quantity updates during bundle processing.
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.19.0

Automatically generated by python-semantic-release
      
    
      
      
- fix:batch labels (#108)
      
    

  


---


## 🚀 v0.18.0 (2026-03-04)





  

    
    
    

### 🔧 Features

    
      
      
        
- Implement reliable incoming rate determination and ensure accurate batch quantity updates during bundle processing.
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.18.0

Automatically generated by python-semantic-release
      
    
      
      
- hotfix: Gümrüksüz exchange rate logic, batch split incoming_rate fix, return validation fix (#106)

- Add 'Gümrüksüz' checkbox to Purchase Receipt İthalat tab
- When checked, use for_buying exchange rate based on posting_date
- Fix zero incoming_rate in split batch entries (api.py)
- Fix batch validation error for Purchase Receipt returns (serial_batch_bundle_doc.py)
      
    

  


---


## 🚀 v0.17.1 (2026-02-24)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **kta-calisma-karti**: define customer_group param to prevent NameError
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.17.1

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.17.0 (2026-02-23)





  

    
    
    

### 🔧 Features

    
      
      
        
- **kta-calisma-karti**: add customer group filter and load-more pagination
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.17.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.16.0 (2026-02-22)





  

    
    
    

### 🔧 Chores

    
      
      
        
- deleted unwanted files
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- Enhance QC workflow by adding 'Reddedildi' status and updating related logic
      
      
    
      
      
        
- Implement real-time updates for Calisma Karti with Socket.IO integration
      
      
    
      
      
        
- Implement real-time updates for QC in Calisma Karti with Socket.IO integration
      
      
    
      
      
        
- Implement real-time updates for Create Calisma Karti with Socket.IO integration
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.16.0

Automatically generated by python-semantic-release
      
    
      
      
- feat/calisma-karti-realtime-events (#103)
      
    

  


---


## 🚀 v0.15.0 (2026-02-19)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- Install setuptools in the CI tests workflow.
      
      
    
      
      
        
- Pin setuptools to a version less than 71 in the CI workflow.
      
      
    
      
      
        
- Install setuptools in the CI tests workflow.
      
      
    
      
      
        
- Pin setuptools to a version less than 71 in the CI workflow.
      
      
    
      
      
        
- so sync rule
      
      
    
      
      
        
- Adjust deleted sales order item handling to only consider delivered quantity and remove duplicate sync job functions.
      
      
    
      
      
        
- Install setuptools in the CI tests workflow.
      
      
    
      
      
        
- Pin setuptools to a version less than 71 in the CI workflow.
      
      
    
      
      
        
- so sync rule
      
      
    
      
      
        
- Adjust deleted sales order item handling to only consider delivered quantity and remove duplicate sync job functions.
      
      
    
      
      
        
- **kta-calisma-karti**: 'item_code' added to listview
      
      
    
      
      
        
- Install setuptools in the CI tests workflow.
      
      
    
      
      
        
- Pin setuptools to a version less than 71 in the CI workflow.
      
      
    
      
      
        
- so sync rule
      
      
    
      
      
        
- Adjust deleted sales order item handling to only consider delivered quantity and remove duplicate sync job functions.
      
      
    
      
      
        
- **kta-calisma-karti**: 'item_code' added to listview
      
      
    

  

  

    
    
    

### 🔧 Build system

    
      
      
        
- Add `setuptools` to `install_requires`.
      
      
    
      
      
        
- Add `setuptools` to `install_requires`.
      
      
    
      
      
        
- Add `setuptools` to `install_requires`.
      
      
    
      
      
        
- Add `setuptools` to `install_requires`.
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- update project dependencies and build configuration.
      
      
    
      
      
        
- update project dependencies and build configuration.
      
      
    
      
      
        
- update project dependencies and build configuration.
      
      
    
      
      
        
- update project dependencies and build configuration.
      
      
    

  

  

    
    
    

### 🔧 Continuous integration

    
      
      
        
- Move setuptools installation after bench setup requirements in tests workflow.
      
      
    
      
      
        
- force reinstall setuptools in GitHub Actions workflow.
      
      
    
      
      
        
- Move setuptools installation after bench setup requirements in tests workflow.
      
      
    
      
      
        
- force reinstall setuptools in GitHub Actions workflow.
      
      
    
      
      
        
- Move setuptools installation after bench setup requirements in tests workflow.
      
      
    
      
      
        
- force reinstall setuptools in GitHub Actions workflow.
      
      
    
      
      
        
- Move setuptools installation after bench setup requirements in tests workflow.
      
      
    
      
      
        
- force reinstall setuptools in GitHub Actions workflow.
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- Staging to main
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- sample order rule
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- Adjust Sales Order field visibility and defaults, and simplify Delivery Note by removing custom logic and changing its base class.
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- sample order rule
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- Adjust Sales Order field visibility and defaults, and simplify Delivery Note by removing custom logic and changing its base class.
      
      
    
      
      
        
- Force close Sales Orders when deleted items have billed amounts exceeding delivered quantities.
      
      
    
      
      
        
- Add a custom buying setting and client script to automatically set Purchase Order currency based on the selected price list.
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- sample order rule
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- Adjust Sales Order field visibility and defaults, and simplify Delivery Note by removing custom logic and changing its base class.
      
      
    
      
      
        
- Force close Sales Orders when deleted items have billed amounts exceeding delivered quantities.
      
      
    
      
      
        
- Add a custom buying setting and client script to automatically set Purchase Order currency based on the selected price list.
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- sample order rule
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- Adjust Sales Order field visibility and defaults, and simplify Delivery Note by removing custom logic and changing its base class.
      
      
    
      
      
        
- Force close Sales Orders when deleted items have billed amounts exceeding delivered quantities.
      
      
    
      
      
        
- Add a custom buying setting and client script to automatically set Purchase Order currency based on the selected price list.
      
      
    
      
      
        
- Filter stock calculations in material requirement and production start week reports by 'Kullanılabilir Stok' warehouse type and update stock balance date to current day.
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **kta-calisma-karti**: minor bug fix and logic improvments
      
      
    
      
      
        
- **kta-calisma-karti**: minor bug fix and logic improvments
      
      
    
      
      
        
- **kta-calisma-karti**: minor bug fix and logic improvments
      
      
    
      
      
        
- **kta-calisma-karti**: minor bug fix and logic improvments
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.15.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.14.0 (2026-02-19)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- Install setuptools in the CI tests workflow.
      
      
    
      
      
        
- Pin setuptools to a version less than 71 in the CI workflow.
      
      
    
      
      
        
- Install setuptools in the CI tests workflow.
      
      
    
      
      
        
- Pin setuptools to a version less than 71 in the CI workflow.
      
      
    
      
      
        
- so sync rule
      
      
    
      
      
        
- Adjust deleted sales order item handling to only consider delivered quantity and remove duplicate sync job functions.
      
      
    
      
      
        
- Install setuptools in the CI tests workflow.
      
      
    
      
      
        
- Pin setuptools to a version less than 71 in the CI workflow.
      
      
    
      
      
        
- so sync rule
      
      
    
      
      
        
- Adjust deleted sales order item handling to only consider delivered quantity and remove duplicate sync job functions.
      
      
    
      
      
        
- **kta-calisma-karti**: 'item_code' added to listview
      
      
    

  

  

    
    
    

### 🔧 Build system

    
      
      
        
- Add `setuptools` to `install_requires`.
      
      
    
      
      
        
- Add `setuptools` to `install_requires`.
      
      
    
      
      
        
- Add `setuptools` to `install_requires`.
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- update project dependencies and build configuration.
      
      
    
      
      
        
- update project dependencies and build configuration.
      
      
    
      
      
        
- update project dependencies and build configuration.
      
      
    

  

  

    
    
    

### 🔧 Continuous integration

    
      
      
        
- Move setuptools installation after bench setup requirements in tests workflow.
      
      
    
      
      
        
- force reinstall setuptools in GitHub Actions workflow.
      
      
    
      
      
        
- Move setuptools installation after bench setup requirements in tests workflow.
      
      
    
      
      
        
- force reinstall setuptools in GitHub Actions workflow.
      
      
    
      
      
        
- Move setuptools installation after bench setup requirements in tests workflow.
      
      
    
      
      
        
- force reinstall setuptools in GitHub Actions workflow.
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- Add a custom buying setting and client script to automatically set Purchase Order currency based on the selected price list
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- sample order rule
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- Adjust Sales Order field visibility and defaults, and simplify Delivery Note by removing custom logic and changing its base class.
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- sample order rule
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- Adjust Sales Order field visibility and defaults, and simplify Delivery Note by removing custom logic and changing its base class.
      
      
    
      
      
        
- Force close Sales Orders when deleted items have billed amounts exceeding delivered quantities.
      
      
    
      
      
        
- Add a custom buying setting and client script to automatically set Purchase Order currency based on the selected price list.
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- sample order rule
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- Adjust Sales Order field visibility and defaults, and simplify Delivery Note by removing custom logic and changing its base class.
      
      
    
      
      
        
- Force close Sales Orders when deleted items have billed amounts exceeding delivered quantities.
      
      
    
      
      
        
- Add a custom buying setting and client script to automatically set Purchase Order currency based on the selected price list.
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **kta-calisma-karti**: minor bug fix and logic improvments
      
      
    
      
      
        
- **kta-calisma-karti**: minor bug fix and logic improvments
      
      
    
      
      
        
- **kta-calisma-karti**: minor bug fix and logic improvments
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.14.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.13.0 (2026-02-13)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **kta-calisma-karti**: if operator error fixed
      
      
    
      
      
        
- **kta-calisma-karti**: calisma-karti-roles-logic
      
      
    
      
      
        
- **kta-calisma-karti**: The 'is_quality_user' check has been added to "get_my_calisma_karti" and "get_calisma_karti_detail" so that users with the Quality Role can view work cards.
      
      
    
      
      
        
- Install setuptools in the CI tests workflow.
      
      
    
      
      
        
- Pin setuptools to a version less than 71 in the CI workflow.
      
      
    
      
      
        
- skip update_rates_logic for return delivery notes during validation.
      
      
    

  

  

    
    
    

### 🔧 Build system

    
      
      
        
- Add `setuptools` to `install_requires`.
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- **kta-calisma-karti**: deleted unwanted files
      
      
    
      
      
        
- update project dependencies and build configuration.
      
      
    

  

  

    
    
    

### 🔧 Continuous integration

    
      
      
        
- Move setuptools installation after bench setup requirements in tests workflow.
      
      
    
      
      
        
- force reinstall setuptools in GitHub Actions workflow.
      
      
    
      
      
        
- add conventional commits check workflow
      
      
    
      
      
        
- add conventional commits check workflow
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **kta-calisma-karti**: sorting added to calisma karti list view
      
      
    
      
      
        
- sample order rule and calisma karti ui logic enhancements
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- sample order rule
      
      
    
      
      
        
- **kta-calisma-karti**: new calisma karti user interface and improvements
      
      
    
      
      
        
- Adjust Sales Order field visibility and defaults, and simplify Delivery Note by removing custom logic and changing its base class.
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **kta-calisma-karti**: minor bug fix and logic improvments
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.13.0

Automatically generated by python-semantic-release
      
    
      
      
- double rate error fixed
      
    

  


---


## 🚀 v0.12.0 (2026-01-24)





  

    
    
    

### 🔧 Features

    
      
      
        
- **frappe-ui**: :building_construction: frappe-ui integration added
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.12.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.11.2 (2026-01-22)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- Ithalat fixed
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.11.2

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.11.1 (2026-01-20)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- sales invoice double rate error
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- stock entry get items from calisma karti added to doctype js. removed from global
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.11.1

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.11.0 (2026-01-15)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- purchase receipt item prices date fix
      
      
    
      
      
        
- multiple receipt bill bug fix
      
      
    
      
      
        
- delivery note price list rate currency fix
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- remove temporary test files
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- overrides for DN and PR exchange rate
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- item price date adjusted
      
      
    
      
      
        
- adjusted exchange rate date
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.11.0

Automatically generated by python-semantic-release
      
    
      
      
- epic: dn pr price sync (#51)
      
    

  


---


## 🚀 v0.10.1 (2026-01-14)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- manufacture stock entry
      
      
    
      
      
        
- partial work order closing problem
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.10.1

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.10.0 (2026-01-13)





  

    
    
    

### 🔧 Features

    
      
      
        
- invoice due date
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.10.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.9.0 (2026-01-12)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- batch sut creation method monkey patching conversion to class overrides
      
      
    
      
      
        
- batch sut creation method monkey patching conversion to class overrides
      
      
    
      
      
        
- use_serial_batch_number field default value "0"
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- implement custom barcode routing and templates for print formats
      
      
    
      
      
        
- enhance serial and batch bundle handling with automatic name generation and background job synchronization for sales orders
      
      
    
      
      
        
- enhance batch processing and bundle name generation in KTA modules
      
      
    
      
      
        
- enhance batch handling in KTAPurchaseReceipt with automatic batch creation and improved submission logic
      
      
    
      
      
        
- improve batch splitting logic in KTAPurchaseReceipt with enhanced flag management and error handling
      
      
    
      
      
        
- implement custom naming logic for Serial and Batch Bundle to reuse SUT prefix from Purchase Receipts
      
      
    
      
      
        
- implement KTAStockEntry override to support manufacturing batch splitting in stock ledger updates
      
      
    
      
      
        
- implement custom barcode routing and templates for print formats
      
      
    
      
      
        
- enhance serial and batch bundle handling with automatic name generation and background job synchronization for sales orders
      
      
    
      
      
        
- enhance batch processing and bundle name generation in KTA modules
      
      
    
      
      
        
- enhance batch handling in KTAPurchaseReceipt with automatic batch creation and improved submission logic
      
      
    
      
      
        
- improve batch splitting logic in KTAPurchaseReceipt with enhanced flag management and error handling
      
      
    
      
      
        
- implement KTAStockEntry override to support manufacturing batch splitting in stock ledger updates
      
      
    
      
      
        
- implement custom naming logic for Serial and Batch Bundle to reuse SUT prefix from Purchase Receipts
      
      
    
      
      
        
- implement batch handling and validation for manufacturing processes
      
      
    
      
      
        
- enhance serial and batch bundle handling with automatic name generation and background job synchronization for sales orders
      
      
    
      
      
        
- enhance batch processing and bundle name generation in KTA modules
      
      
    
      
      
        
- enhance batch handling in KTAPurchaseReceipt with automatic batch creation and improved submission logic
      
      
    
      
      
        
- improve batch splitting logic in KTAPurchaseReceipt with enhanced flag management and error handling
      
      
    
      
      
        
- implement custom naming logic for Serial and Batch Bundle to reuse SUT prefix from Purchase Receipts
      
      
    
      
      
        
- implement KTAStockEntry override to support manufacturing batch splitting in stock ledger updates
      
      
    
      
      
        
- enhance serial and batch bundle handling with automatic name generation and background job synchronization for sales orders
      
      
    
      
      
        
- enhance batch processing and bundle name generation in KTA modules
      
      
    
      
      
        
- enhance batch handling in KTAPurchaseReceipt with automatic batch creation and improved submission logic
      
      
    
      
      
        
- improve batch splitting logic in KTAPurchaseReceipt with enhanced flag management and error handling
      
      
    
      
      
        
- implement custom naming logic for Serial and Batch Bundle to reuse SUT prefix from Purchase Receipts
      
      
    
      
      
        
- implement KTAStockEntry override to support manufacturing batch splitting in stock ledger updates
      
      
    
      
      
        
- implement batch handling and validation for manufacturing processes
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- batch sut creation code cleanup
      
      
    
      
      
        
- remove before_insert event for Serial and Batch Bundle in Stock Entry validation
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.9.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.8.3 (2026-01-08)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- batch_sut_creation
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.8.3

Automatically generated by python-semantic-release
      
    
      
      
- Fix/batch_sut_creation (#41)
      
    
      
      
- Feat:batch sut creation (#40)
      
    

  


---


## 🚀 v0.8.2 (2025-12-17)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- update method path for stock reconciliation job creation
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.8.2

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.8.1 (2025-12-17)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **kta_stock**: implement background job for bulk stock reconciliation document creation
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.8.1

Automatically generated by python-semantic-release
      
    
      
      
- fix/stock-reco-bulk-fix (#38)
      
    

  


---


## 🚀 v0.8.0 (2025-12-17)





  

    
    
    

### 🔧 Features

    
      
      
        
- **kta_stock**: added kta_stock & enhance Stock Reconciliation Dashboard with date filtering and validation
      
      
    
      
      
        
- **kta_stock**: add kta_stock module and related files
      
      
    
      
      
        
- **kta_stock**: add Stock Reconciliation Dashboard page and related files
      
      
    
      
      
        
- **kta_stock**: implement Stock Reconciliation dashboard event handlers and API
      
      
    
      
      
        
- **kta_stock**: add server-side access control for Stock Reconciliation Dashboard
      
      
    
      
      
        
- **kta_stock**: add Stock Reconciliation Dashboard components and ui setup
      
      
    
      
      
        
- **kta_stock**: add validation for stock entry and draft stock reconciliation locks
      
      
    
      
      
        
- **kta_stock**: enhance Stock Reconciliation Dashboard with date filtering and validation
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **kta_stock**: clean up code structure and improve readability in App.vue
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.8.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.7.1 (2025-12-15)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- :bug: implement background job for sales order synchronization
      
      
    
      
      
        
- enhance sales order synchronization with queued status handling and logging
      
      
    
      
      
        
- update sales order sync log creation and status handling
      
      
    
      
      
        
- handle validation errors for deleted sales orders in sync log
      
      
    
      
      
        
- :bug: implement background job for sales order synchronization
      
      
    
      
      
        
- enhance sales order synchronization with queued status handling and logging
      
      
    
      
      
        
- update sales order sync log creation and status handling
      
      
    
      
      
        
- handle validation errors for deleted sales orders in sync log
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.7.1

Automatically generated by python-semantic-release
      
    
      
      
- # 🔀 fix: sales order update bug fix (#36)
      
    

  


---


## 🚀 v0.7.0 (2025-12-13)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **labeler**: restructure file patterns for improved clarity in labeler configuration
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- add GitHub issue/PR templates and workflow automations
      
      
    

  

  

    
    
    

### 🔧 Continuous integration

    
      
      
        
- add auto-assign reviewers and auto-label workflows
      
      
    

  

  

    
    
    

### 🔧 Documentation

    
      
      
        
- add issue and PR templates
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **stock-reconciliation**: bulk create stock reconciliations by warehouse group
      
      
    
      
      
        
- **stock-reconciliation**: add UI action to bulk create reconciliations
      
      
    
      
      
        
- **stock-reconciliation**: simplify item removal logic to retain all rows on submit
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- rename keys in labeler configuration for clarity
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.7.0

Automatically generated by python-semantic-release
      
    
      
      
- Feat: bulk stock reconciliation by warehouse group (#34)
      
    

  


---


## 🚀 v0.6.2 (2025-12-11)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- Add KTA SO Sync Detail DocType and related functionality
      
      
    
      
      
        
- Correct module name in KTA SO Sync Detail and improve error logging in KTA SO Sync Log
      
      
    
      
      
        
- Enhance sales order sync process with improved logging and optional customer filter
      
      
    
      
      
        
- Optimize sales order update process with batch processing and improved logging
      
      
    
      
      
        
- Improve error handling and logging during sales order sync log insertion
      
      
    
      
      
        
- Refactor sales order sync logic for improved customer and item handling
      
      
    
      
      
        
- Refactor sales order update comparison logic for improved previous record retrieval
      
      
    
      
      
        
- Add KTA SO Sync Detail DocType and related functionality
      
      
    
      
      
        
- Correct module name in KTA SO Sync Detail and improve error logging in KTA SO Sync Log
      
      
    
      
      
        
- Enhance sales order sync process with improved logging and optional customer filter
      
      
    
      
      
        
- Optimize sales order update process with batch processing and improved logging
      
      
    
      
      
        
- Improve error handling and logging during sales order sync log insertion
      
      
    
      
      
        
- Refactor sales order sync logic for improved customer and item handling
      
      
    
      
      
        
- Refactor sales order update comparison logic for improved previous record retrieval
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.6.2

Automatically generated by python-semantic-release
      
    
      
      
- Add KTA SO Sync Detail DocType and enhance sales order sync functionality (#28)
      
    

  


---


## 🚀 v0.6.1 (2025-12-11)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **stock-reconciliation**: renamed api folder api to rest-api and fixed js endpoint
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.6.1

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.6.0 (2025-12-10)





  

    
    
    

### 🔧 Features

    
      
      
        
- stabilize Stock Reconciliation items for physical count workflow
      
      
    
      
      
        
- **stock-reconciliation**: keep all items while document is draft
      
      
    
      
      
        
- **stock-reconciliation**: add static items API based on current bin stock
      
      
    
      
      
        
- **stock-reconciliation**: use custom static items API in fetch dialog
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.6.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.5.0 (2025-12-08)





  

    
    
    

### 🔧 Features

    
      
      
        
- Add GitHub Pages documentation configuration and layout
      
      
    
      
      
        
- Add configuration for GitHub Pages documentation
      
      
    
      
      
        
- Add initial documentation layout and styles for erpnextkta for github pages
      
      
    
      
      
        
- Add GitHub Pages gem configuration to Gemfile
      
      
    
      
      
        
- Add *.lock files to .gitignore
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.5.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.4.0 (2025-12-08)





  

    
    
    

### 🔧 Chores

    
      
      
        
- Remove unused KTA Supply On, KTA Supply On Head, and KTA Supply On Step doctype files and their associated scripts and configurations to clean up the codebase.
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- Add KTA Sales Order Update module
      
      
    
      
      
        
- Remove unused KTA Supply On Entry and KTA Supply On Evaluation doctypes
      
      
    
      
      
        
- Add kta_sales module definition and update modules list
      
      
    
      
      
        
- Import additional modules for enhanced sales order synchronization functionality
      
      
    
      
      
        
- Initialize kta_sales module with empty __init__.py file
      
      
    
      
      
        
- Create __init__.py file for kta_sales module
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- KTASalesOrderUpdateEntry class
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.4.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.3.5 (2025-12-07)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- update release notes and changelog templates for improved commit description handling
      
      
    
      
      
        
- update python-semantic-release version constraint to allow 10.x
      
      
    
      
      
        
- update semantic release configuration for version variables
      
      
    
      
      
        
- change commit parser from 'angular' to 'conventional'
      
      
    
      
      
        
- Update README.md with detailed user and developer sections
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- revert app version to 0.3.4
      
      
    
      
      
        
- Update version to 0.3.4 and add changelog templates
      
      
    
      
      
        
- update version to 0.3.4 in project files
      
      
    
      
      
        
- add semantic release changelog templates
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.3.5

Automatically generated by python-semantic-release
      
    
      
      
- 0.3.5

Automatically generated by python-semantic-release
      
    
      
      
- Fix: changelog release templates

* Refactor: changelog template for better clarity

* Refactor: release notes template for clarity
      
    

  


---


## 🚀 v0.3.4 (2025-12-07)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- stabilize Vue header teleport and unify step component UI
      
      
    
      
      
        
- stabilize page header by creating dedicated teleport target
      
      
    

  

  

    
    
    

### 🔧 Code style

    
      
      
        
- unify UI styles across StepJobCard and StepOperation components
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- move teleport target to .kta-ck-header for reliability
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.3.4

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.3.3 (2025-12-07)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- Remove redundant test execution steps from CI workflow
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.3.3

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.3.2 (2025-12-07)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- Add additional apps to CI workflow for testing
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.3.2

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.3.1 (2025-12-07)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- Add KTA Customer Group DocType with initial structure
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.3.1

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.3.0 (2025-12-06)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **calisma_karti**: correct method path for callIslemYap function
      
      
    
      
      
        
- **calisma_karti**: correct page reference and bundle import for KTA Calisma Karti
      
      
    
      
      
        
- **api**: rename parameter in get_job_card_by_barcode function for clarity and add operator department tag handling in create_calisma_karti
      
      
    
      
      
        
- **ui**: correct page show event handler and improve header content clearing in Vue app
      
      
    
      
      
        
- **calisma_karti**: update module reference to kta_calisma_karti in custom field
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- update .gitignore to include additional files and directories
      
      
    
      
      
        
- title default changed to null
      
      
    
      
      
        
- code readability and cleanliness
      
      
    
      
      
        
- renamed page and js files
      
      
    
      
      
        
- renamed folder kta_calisma_karti to kta-calisma-karti
      
      
    
      
      
        
- page folder name revert kta_calisma_karti
      
      
    
      
      
        
- **fix**: revert page files to kta_calisma_karti
      
      
    
      
      
        
- **operasyon_duruslari**: moved DocType and JSON configuration for kta_calisma_karti module
      
      
    
      
      
        
- **kta_operasyon_grubu**: moved KTA Operasyon Grubu DocType and related files for kta_calisma_karti module
      
      
    
      
      
        
- **hooks**: remove unused custom field filter for Calisma Karti
      
      
    
      
      
        
- **calisma_karti**: remove custom field JSON configuration for Calisma Karti
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- Add KTA Calisma Karti module with Vue integration
      
      
    
      
      
        
- **kta_calisma_karti**: add new module definition and update modules list
      
      
    
      
      
        
- **calisma_karti**: implement Calisma Karti doctype with custom fields and functionality
      
      
    
      
      
        
- **calisma_karti_hurda**: add Calisma Karti Hurda doctype with fields and functionality
      
      
    
      
      
        
- **kta_calisma_karti_operasyonlari**: add KTA Calisma Karti Operasyonlari doctype with fields and functionality
      
      
    
      
      
        
- **calisma_karti**: add __init__.py files for kta_calisma_karti and doctype modules
      
      
    
      
      
        
- **calisma_karti**: add initial Vue components for Calisma Karti
      
      
    
      
      
        
- **calisma_karti**: add initial files for KTA Calisma Karti page and Vue integration
      
      
    
      
      
        
- **calisma_karti**: implement multi-step form for Calisma Karti with Vue components
      
      
    
      
      
        
- **calisma_karti**: add API functions for retrieving and creating Calisma Karti documents
      
      
    
      
      
        
- **app/ui/ux**: added loading helper, card re-creation wizard, ui/ux improvments
      
      
    
      
      
        
- add StepJobCardSearch component for job card barcode input
      
      
    
      
      
        
- **ui/ux**: enhance StepIndicator component with mobile compact view and improved step tracking
      
      
    
      
      
        
- **api**: add early validation for Job Card retrieval by barcode
      
      
    
      
      
        
- **api**: update Job Card retrieval to include early Work Order validation
      
      
    
      
      
        
- **workspace**: add hızlı tarama workspace configuration with initial content and structure
      
      
    
      
      
        
- **calisma_karti**: add custom field for İş Emri in Calisma Karti
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **calisma_karti**: add custom fields and property setters for Calisma Karti
      
      
    
      
      
        
- **calisma_karti**: optimize page load and Vue integration for Calisma Karti
      
      
    
      
      
        
- **hooks**: clean up commented code and improve readability
      
      
    
      
      
        
- **api**: update field names and improve error handling in create_calisma_karti
      
      
    
      
      
        
- **components**: clean up code and improve readability in StepOperation and StepUser components
      
      
    
      
      
        
- **App**: implement dynamic step descriptions and integrate StepIndicator component
      
      
    
      
      
        
- **ui/ux**: StepWorkstation flag added
      
      
    
      
      
        
- **ui/ux**: added user search and ui improvments
      
      
    
      
      
        
- **ui/ux**: StepJobCard ui/ux improvments
      
      
    
      
      
        
- **ui/ux**: ui/ux behaviors improved
      
      
    
      
      
        
- **calisma_karti**: clean up page load logic and remove redundant Vue mount
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.3.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.2.2 (2025-12-06)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- Specify Frappe branch version during bench initialization
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.2.2

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.2.1 (2025-12-06)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- Update app retrieval to specify branch for erpnext for ci
      
      
    
      
      
        
- **ci**: Enhance CI workflow to install erpnext and setup test site
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- update author email in setup.py and remove unused test.txt file
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.2.1

Automatically generated by python-semantic-release
      
    
      
      
- fix(ci):Update CI workflow and author email, remove unused file
      
    

  


---


## 🚀 v0.2.0 (2025-12-06)





  

    
    
    

### 🔧 Features

    
      
      
        
- **work-order**: Automatically update Work Order status when Job Card starts
      
      
    
      
      
        
- **hooks**: wire Job Card update event to custom Work Order status handler
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.2.0

Automatically generated by python-semantic-release
      
    

  


---


## 🚀 v0.1.0 (2025-12-06)





  

    
    
    

### 🔧 Bug fixes

    
      
      
        
- **ci**: update version_variables format for semantic-release
      
      
    

  

  

    
    
    

### 🔧 Chores

    
      
      
        
- Update the GitHub Actions workflow to utilize a personal access token for authentication.
      
      
    
      
      
        
- enable zero version support in semantic release configuration
      
      
    
      
      
        
- update semantic release configuration for versioning and commit parser
      
      
    
      
      
        
- update GitHub Actions workflow to use PAT_TOKEN for authentication
      
      
    
      
      
        
- adjust the commit parser to use the Angular style.
      
      
    
      
      
        
- enable zero version support in semantic release configuration
      
      
    
      
      
        
- update semantic release configuration for versioning and commit parser
      
      
    
      
      
        
- enable zero version support in semantic release configuration
      
      
    
      
      
        
- configure python-semantic-release with pyproject version
      
      
    

  

  

    
    
    

### 🔧 Features

    
      
      
        
- **ci**: add GitHub Actions workflow for CI with testing setup
      
      
    
      
      
        
- **ci**: introduce semantic-release with conventional commits and automated versioning
      
      
    
      
      
        
- Add kta_mrp module definition and update modules.txt
      
      
    
      
      
        
- **refactor**: Add new reports for production planning and purchasing
      
      
    
      
      
        
- **refactor**: Add custom weekly production field to item doctype
      
      
    
      
      
        
- **refactor**: Update module references from erpnextkta to kta_mrp in reports and JSON configurations
      
      
    
      
      
        
- **refactor**: Update module reference from erpnextkta to kta_mrp in item.json
      
      
    
      
      
        
- **refactor**: Format item.json for improved readability and maintainability
      
      
    
      
      
        
- **refactor**: Update report metadata and indices for consistency in kta_mrp module
      
      
    
      
      
        
- **refactor**: Update module import paths in capacity_planning_report for consistency
      
      
    

  

  

    
    
    

### 🔧 Refactoring

    
      
      
        
- **kta_mrp**: move reports to new module & update import paths
      
      
    

  

  

    
    
    

### 🔧 Unknown

    
      
      
- 0.1.0

Automatically generated by python-semantic-release
      
    
      
      
- feat:Add CI workflow with testing setup and update version_variables format (#6)
      
    
      
      
- Hotfix/stock entry dialog (#2)
      
    
      
      
- Main mrp changes (#1)

* Default supplier and item name columns added to Material requirement report

* Fields are added to all stages

---------

Co-authored-by: alpkanoz <ozturk.alpkan@gmail.com>
      
    
      
      
- production start week formula correction
      
    
      
      
- Mandatory fields are added.
      
    
      
      
- Adding field of non_conformance in erpnextkta app
      
    
      
      
- Calisma karti autoname fix
      
    
      
      
- Calisma Karti filters, naming rule changes
      
    
      
      
- Calisma Karti custom fields
      
    
      
      
- troubleshooting AI changes
      
    
      
      
- Purchase order moq override, Calisma karti update
      
    
      
      
- troubleshooting AI changes
      
    
      
      
- troubleshooting AI changes
      
    
      
      
- troubleshooting AI changes
      
    
      
      
- supply_on: evaluate sales orders after processing; add evaluation endpoint
      
    
      
      
- troubleshooting AI changes
      
    
      
      
- troubleshooting AI changes
      
    
      
      
- Update process_supply_on method to find customer through Address doctype links child table using custom_eski_kod field
      
    
      
      
- troubleshooting AI changes
      
    
      
      
- refactoring api.py
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- material planning report fieldname change
      
    
      
      
- hata giderme
      
    
      
      
- alpkan calisma karti + mrp
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- kta machine capability study for quailty
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- özel alanlar
      
    
      
      
- GKK ve etiketler düzenleniyor.
      
    
      
      
- GKK ve etiketler düzenleniyor.
      
    
      
      
- GKK ve etiketler düzenleniyor.
      
    
      
      
- GKK ve etiketler düzenleniyor.
      
    
      
      
- GKK ve etiketler düzenleniyor.
      
    
      
      
- GKK ve etiketler düzenleniyor.
      
    
      
      
- GKK ve etiketler düzenleniyor.
      
    
      
      
- GKK ve etiketler düzenleniyor.
      
    
      
      
- GKK ve etiketler düzenleniyor.
      
    
      
      
- GKK ve etiketler düzenleniyor.
      
    
      
      
- Canlıdaki değişiklikler aktarılıyor
      
    
      
      
- Canlıdaki değişiklikler aktarılıyor
      
    
      
      
- Canlıdaki değişiklikler aktarılıyor
      
    
      
      
- Canlıdaki değişiklikler aktarılıyor
      
    
      
      
- Canlıdaki değişiklikler aktarılıyor
      
    
      
      
- Canlıdaki değişiklikler aktarılıyor
      
    
      
      
- Canlıdaki değişiklikler aktarılıyor
      
    
      
      
- Canlıdaki değişiklikler aktarılıyor
      
    
      
      
- Canlıdaki değişiklikler aktarılıyor
      
    
      
      
- Canlıdaki değişiklikler aktarılıyor
      
    
      
      
- Canlıdaki değişiklikler aktarılıyor
      
    
      
      
- Canlıdaki değişiklikler aktarılıyor
      
    
      
      
- Zebra Printer setup and label count corrected
      
    
      
      
- Zebra Printer setup and label count corrected
      
    
      
      
- Zebra Printer setup and label count corrected
      
    
      
      
- BOM to Item set custom index
      
    
      
      
- BOM to Item set custom index
      
    
      
      
- BOM to Item set custom index
      
    
      
      
- zebra
      
    
      
      
- Kta data update, send data to printer, zebra formatter
      
    
      
      
- Kta data update, send data to printer, zebra formatter
      
    
      
      
- db commit
      
    
      
      
- refactor
      
    
      
      
- 8D form update
      
    
      
      
- 8D form update
      
    
      
      
- 8D form updates
      
    
      
      
- 8d
      
    
      
      
- 8d
      
    
      
      
- new codes
      
    
      
      
- son güncellemeler
      
    
      
      
- all Purchase Receipt
      
    
      
      
- all changes
      
    
      
      
- all changes
      
    
      
      
- d1 takım üyeleri
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- antrepo beyannamesi
      
    
      
      
- Purchase receipt debug
      
    
      
      
- Purchase Receipt overriding
      
    
      
      
- Purchase Receipt overriding
      
    
      
      
- Customer Income Account assignment
      
    
      
      
- Customer Income Account
      
    
      
      
- Customer Income Account
      
    
      
      
- 8D updates
      
    
      
      
- 8D updates
      
    
      
      
- customizations on 8D
      
    
      
      
- 3D modified
      
    
      
      
- customizations on 8D
      
    
      
      
- Client Script
      
    
      
      
- adding workspace
      
    
      
      
- new workspace
      
    
      
      
- remote changes applied
      
    
      
      
- eski kod alanları eklendi
      
    
      
      
- custom changes uploaded
      
    
      
      
- asset_category fixture immature
      
    
      
      
- Purchase Receipt
      
    
      
      
- Purchase Receipt
      
    
      
      
- Purchase Receipt
      
    
      
      
- Purchase Receipt
      
    
      
      
- Purchase Receipt
      
    
      
      
- Purchase Receipt
      
    
      
      
- D1 takım üyeleri
      
    
      
      
- D1 takım üyeleri
      
    
      
      
- D1 takım üyeleri
      
    
      
      
- D1 takım üyeleri
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Antrepo Beyanname No
      
    
      
      
- Purchase Receipt overriding
      
    
      
      
- Purchase Receipt overriding
      
    
      
      
- Delivery Note localization
      
    
      
      
- Delivery Note localization
      
    
      
      
- Added Income Account to party account
      
    
      
      
- Added Income Account to party account
      
    
      
      
- Added Income Account to party account
      
    
      
      
- Added Income Account to party account
      
    
      
      
- Added Income Account to party account
      
    
      
      
- Added Income Account to party account
      
    
      
      
- added role profiles
      
    
      
      
- added role profiles
      
    
      
      
- Item updates for Terminal and Kablo
      
    
      
      
- 8D form updates
      
    
      
      
- 8D form updates
      
    
      
      
- 8D form updates
      
    
      
      
- Quality Feedback sum Client Script added
      
    
      
      
- Quality Feedback sum Client Script added
      
    
      
      
- Quality Feedback sum Client Script added
      
    
      
      
- Quality Feedback sum Client Script added
      
    
      
      
- KTA Kalite Workspace
      
    
      
      
- KTA Kalite Workspace
      
    
      
      
- Property setters reset
      
    
      
      
- Property setters reset
      
    
      
      
- Property setters reset
      
    
      
      
- Property setters reset
      
    
      
      
- Property setters reset
      
    
      
      
- BOM Ürünü özelleştirmeleri
      
    
      
      
- BOM Ürünü özelleştirmeleri
      
    
      
      
- BOM Ürünü özelleştirmeleri
      
    
      
      
- operasyon grubu
      
    
      
      
- operasyon grubu
      
    
      
      
- operasyon grubu
      
    
      
      
- operasyon grubu
      
    
      
      
- operasyon grubu
      
    
      
      
- operasyon grubu
      
    
      
      
- operasyon grubu
      
    
      
      
- Kalite Geribildirim Değerlendirmesine tarih eklendi
      
    
      
      
- Kalite Geribildirimine Değerlendirme toplamı eklendi
      
    
      
      
- Kalite Kontrolü Barkod Kontrol alanı Barkoda döndürüldü
      
    
      
      
- Purchase Receipt üzerine workflow_state eklendi
      
    
      
      
- İthalat kısa malzeme açıklamaları
      
    
      
      
- 8D formu düzenlendi
      
    
      
      
- 8D formu düzenlendi
      
    
      
      
- 8D formu düzenlendi
      
    
      
      
- 8D formu düzenlendi
      
    
      
      
- 8D formu düzenlendi
      
    
      
      
- Doğru Doctype Link yapıldı (Gümrük Müdürlükleri)
      
    
      
      
- İthalat tab'ine alanlar eklendi
      
    
      
      
- varlık kategorisi fixture added
      
    
      
      
- varlık kategorisi fixture added
      
    
      
      
- Satış Sipariş Kalemi'nde Müşteri İndeksi Allow on Submit kaldırıldı
      
    
      
      
- Sanal veri tiplerin düzenlendi
      
    
      
      
- Sanal veri tiplerin düzenlendi
      
    
      
      
- Malzeme Kalemine KalemineÜrün ağacına Malzeme Grubu eklendi
Gümrük Müdürlükleri ve Bölge Müdürlükleri eklendi
      
    
      
      
- Malzeme Kalemine Kalemine BOM Müşteri Indeksi eklendi
      
    
      
      
- Satış Siparişi Kalemine BOM Müşteri Indeksi eklendi
      
    
      
      
- Ölçü Metodu fixture yapıldı
      
    
      
      
- Antrepo alanı açıldı
      
    
      
      
- İthalat kontrol değerinin varsayılanı 0'a eşitlendi
      
    
      
      
- İthalat kontrol değerinin varsayılanı 0'a eşitlendi
      
    
      
      
- Satınalma İrsaliyesine ithalat ve etiketleme geliştirmelerine ait iş akışı tanımlanıyor
      
    
      
      
- Satınalma İrsaliyesine ithalat ve etiketleme geliştirmelerine ait iş akışı tanımlanıyor
      
    
      
      
- Satınalma İrsaliyesine ithalat ve etiketleme geliştirmelerine ait iş akışı tanımlanıyor
      
    
      
      
- Kalite 8D formu eklendi
      
    
      
      
- Kalite Kontrolüne Borkod Kontrolü alanı eklendı
      
    
      
      
- Ürün Kalite Kontrol Parametreleri ek alanı Ölçü Metodu eklendi
      
    
      
      
- kalite için Ölçü Metodu DocType tanımlandı
      
    
      
      
- Ürün Müşteri Detayı üzerinde Referans Açıklaması alanı açıldı, Ürün Tedarikçisi üzerinde Tedarikçi Parça Açıklaması alanı açıldı
      
    
      
      
- Ürün Ağacı üzerinde Müşteri İndeksi alanı açıldı
      
    

  


---
