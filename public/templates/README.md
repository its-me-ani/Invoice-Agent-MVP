# 🎛️ Platform-Based Template Selection and Rendering

This document details how **Invoice Pro** dynamically determines and renders templates based on the user's platform (e.g., iPhone/iOS mobile vs. iPad/tablet) using Ionic's platform detection utilities and responsive thresholds.

---

## 🏛️ Template System Architecture

Templates are located in the `public/templates` directory and are split into metadata and layout/data definitions:

- **Metadata (`public/templates/meta/{id}-meta.json`)**: Contains details such as name, price, description, preview image, and target platform device.
  - *Example schema key*: `"device": "mobile"` (for phones) or `"device": "tablet"` (for iPad/tablets).
- **Data (`public/templates/data/{id}.json`)**: Contains the raw SocialCalc spreadsheet (`msc`), cell mapping schemas (`appMapping`), and default footer buttons.

---

## 📱 Platform Detection Logic

The application classifies devices into two main form factors for layout optimization:
1. **Mobile / Phone (e.g., iPhone)**
2. **Tablet / iPad (e.g., iPad Pro, iPad Air, or viewport width $\ge 768\text{px}$)**

```mermaid
graph TD
    A[User clicks 'Create' Invoice] --> B{Check Platform & Screen Width}
    B -- "isPlatform('tablet') || isPlatform('ipad') || width >= 768px" --> C[Select Tablet Template 100002]
    B -- "Otherwise (Mobile / Phone)" --> D[Select Mobile Template 100001]
    C --> E[Set Active Template ID in Local Storage]
    D --> E
    E --> F[Navigate to /app/editor/invoice?template=ID]
    F --> G[InvoicePage Loads & Renders Template in SocialCalc]
```

### Technical Platform Evaluation
A device is recognized as a tablet/iPad if any of the following evaluations return true:
- `isPlatform('tablet')` (Ionic utility)
- `isPlatform('ipad')` (Ionic utility)
- `window.innerWidth >= 768` (Responsive window breakpoint fallback)

---

## 🔍 Code References & Implementations

Below are the exact code implementations and references where the platform template selection and initialization occur:

### 1. Template Pre-calculation (Pre-loading link)
Before the creation trigger, the list component evaluates the current platform to construct the default active URL link containing the correct template ID.
- **Location**: [src/components/Files/Files.tsx:L97-111](file:///Users/anirudhsharma/Desktop/C4GT/CRAP/Invoice-MVP-ios/src/components/Files/Files.tsx#L97-L111)
- **Implementation**:
  ```typescript
  let templateId = await localTemplateService.getActiveTemplateId();
  if (!templateId) {
    if (storeTemplates.items.length > 0) {
      const mobile = storeTemplates.items.find((t: any) => t.device === 'mobile');
      const tablet = storeTemplates.items.find((t: any) => t.device === 'tablet');

      if (isPlatform('mobile') && !isPlatform('tablet') && !isPlatform('ipad') && mobile) {
        templateId = mobile.id;
      } else if ((isPlatform('tablet') || isPlatform('ipad')) && tablet) {
        templateId = tablet.id;
      } else {
        templateId = storeTemplates.items[0].id;
      }
    }
  }
  ```

### 2. Creation Logic on File List Page
When creating a new invoice directly from the Files Manager screen, the app dynamically determines the template ID using a combination of Ionic platforms and screen dimensions.
- **Location**: [src/components/Files/Files.tsx:L165-182](file:///Users/anirudhsharma/Desktop/C4GT/CRAP/Invoice-MVP-ios/src/components/Files/Files.tsx#L165-L182)
- **Implementation**:
  ```typescript
  let templateId: number | string | null = null;
  const storeTemplates = await localTemplateService.fetchStoreTemplates(1, 100);

  if (storeTemplates.items.length > 0) {
    const mobile = storeTemplates.items.find((t: any) => t.device === 'mobile');
    const tablet = storeTemplates.items.find((t: any) => t.device === 'tablet');

    const isTabletDevice = isPlatform('tablet') || isPlatform('ipad') || (window.innerWidth >= 768);

    if (isTabletDevice && tablet) {
      templateId = tablet.id;
    } else if (mobile) {
      templateId = mobile.id;
    } else {
      templateId = storeTemplates.items[0].id; // Fallback
    }
  }
  ```

### 3. Creation Logic from Dashboard Layout Header
When creating a new invoice via the Dashboard's primary headers, the platform check dynamically assigns the iPad or iPhone template before redirecting.
- **Location**: [src/components/DashboardLayout.tsx:L85-106](file:///Users/anirudhsharma/Desktop/C4GT/CRAP/Invoice-MVP-ios/src/components/DashboardLayout.tsx#L85-L106)
- **Implementation**:
  ```typescript
  // Always determine template based on current platform for new invoices
  let templateId: number | string | null = null;

  const templates = await localTemplateService.fetchStoreTemplates(1, 100);
  if (templates.items.length > 0) {
      const mobile = templates.items.find(t => t.device === 'mobile');
      const tablet = templates.items.find(t => t.device === 'tablet');

      // Platform detection logic
      const isTabletDevice = isPlatform('tablet') || isPlatform('ipad') || (window.innerWidth >= 768);

      if (isTabletDevice && tablet) {
          templateId = tablet.id;
      } else if (mobile) {
          // Default to mobile for phones or fallback
          templateId = mobile.id;
      } else {
          // Fallback to first available if specific platform template missing
          templateId = templates.items[0].id;
      }
  }
  ```

### 4. Template Rendering & Loading
Once the app routes to `/app/editor/invoice?template={templateId}`, the editor screen retrieves the template data, dynamically compiles the editable cells, updates the MultiSheet Calc (MSC) content, and boots up SocialCalc.
- **Location**: [src/pages/InvoicePage.tsx:L1192-1250](file:///Users/anirudhsharma/Desktop/C4GT/CRAP/Invoice-MVP-ios/src/pages/InvoicePage.tsx#L1192-L1250)
- **Key Flow**:
  1. Retrieve active template data using `localTemplateService.fetchStoreTemplate(templateId)`.
  2. Parse the structure and run cell allowlist generation:
     ```typescript
     const editableCells = generateEditableCells(templateData.appMapping, 'sheet1');
     ```
  3. Inject `EditableCells` into the `msc` structure:
     ```typescript
     const mscWithEditableCells = {
       ...templateData.msc,
       EditableCells: editableCells
     };
     ```
  4. Boot SocialCalc using the processed JSON content:
     ```typescript
     AppGeneral.initializeApp(JSON.stringify(mscWithEditableCells));
     ```
