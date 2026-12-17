# Architecture de Windows NT — guide de lecture du WRK v1.2

> Guide en français pour étudier le code C et l'assembleur du noyau NT, à partir de ce dépôt. Objectif : comprendre les problèmes de conception, les structures, les appels et les événements, puis naviguer de manière autonome dans les sources.

## Périmètre et méthode

Le [README](README.md) indique que le WRK v1.2 cible la génération NT 5.2 (Windows Server 2003 SP1 x86 et Windows XP Professional x64). Ce n'est pas le noyau Windows 10/11. Le chargeur, la HAL, les systèmes de fichiers et les drivers matériels ne sont pas fournis en source ; PnP, Power et certaines fonctions de vérification sont incomplets ou exclus. Respecter la licence du dépôt : il s'agit d'une documentation d'étude, sans reproduction de corps de fonctions.

Les chemins ci-dessous sont relatifs à la racine du dépôt. Les graphes sont des **sous-graphes d'appels sélectionnés**, et non un inventaire exhaustif du noyau. Les appels directs représentatifs ont été relevés par lecture et recherche de symboles dans les fichiers de la branche master ; il peut s'agir de macros ou d'inlines. Les branches conditionnelles et alternatives sont agrégées. Aucun graphe ne prouve l'ordre temporel de toutes les opérations. Les frontières externes, appels indirects et relations d'ordonnancement sont signalés ; les dépendances non établies ne sont pas présentées comme des appels C directs. Les corps de toutes les feuilles n'ont pas été analysés. Ni compilation ni trace d'exécution n'ont été effectuées.

### Lire la nomenclature

| Préfixe | Rôle habituel |
|---|---|
| Nt / Zw | Services natifs, variantes de mode d'appel |
| Ob / Obp | Object Manager, helpers privés |
| Ex / Exp | Executive, synchronisation, allocation, workers |
| Ke / Ki | Kernel, primitives et implémentation interne |
| Ps / Psp | Processus et threads |
| Mm / Mi | Mémoire virtuelle, helpers internes |
| Io / Iop / Iof / Iopf | I/O Manager, chemins internes et wrappers |
| Cc | Cache Manager |
| Se / Sep | Sécurité |
| Hal | Abstraction matérielle |
| Rtl | Bibliothèque runtime |

### Carte mentale

Utilisateur → ntdll → entrée syscall (Ki, assembleur) → service Nt → gestionnaires Executive (Ob, Io, Mm, Se, Ps, Cc) → primitives Ke/Ki → HAL / CPU / drivers. Les appels peuvent traverser ces couches dans les deux sens ; par exemple Mm demande une I/O pour résoudre un défaut de page.

### Légende des graphes DOT

- Trait plein foncé : appel direct ou invocation de macro observée.
- Trait plein violet « ASM » : entrée ou appel impliquant de l'assembleur.
- Tirets bleus « indirect » : pointeur de fonction / table / callback ; certaines frontières de dispatch sont documentaires.
- Tirets orange « asynchrone » : file, interruption, callback ou reprise ultérieure ; ce n'est pas un appel direct.
- Pointillés gris « concept / à vérifier » : dépendance architecturale, transition, frontière externe ou chemin non vérifié dans ce dépôt.
- Une arborescence est une projection du graphe, pas une pile réelle ; « voir ailleurs » évite de répéter des sous-arbres ou des cycles. Les feuilles ne sont pas nécessairement les fonctions les plus basses possibles.

## Sommaire

1. [Object Manager (Ob) : identité, handles et durée de vie](#01-object-manager)
2. [Boot process : initialiser le noyau sans dépendances circulaires](#02-boot)
3. [Bootloader : informations transmises au noyau et structures WRK](#22-bootloader-handoff)
4. [Memory Manager (Mm) : mémoire virtuelle, pages et défauts](#03-memory)
5. [Scheduler (Ke) : du thread bloqué au processeur](#04-scheduler)
6. [Syscall : franchissement contrôlé de la frontière utilisateur/noyau](#05-syscall)
7. [Security Reference Monitor (Se) : décisions d'accès](#06-security)
8. [Driver management (Io/Mm) : chargement et objets de pilotes](#07-driver-management)
9. [I/O Manager : IRP, dispatch et complétion](#08-io)
10. [Cache Manager (Cc) : cache de fichiers et write-back](#09-cache)
11. [Mutex, mutant et synchronisation : exclure les accès concurrents](#10-mutex)
12. [Interruptions, ISR, DPC et APC](#11-interruptions)
13. [Driver models : legacy NT, WDM, filtres, KMDF et UMDF](#12-driver-models)
14. [Événements : signalement, wait, timeout et reprise](#13-events)
15. [HAL — Hardware Abstraction Layer](#16-hal)
16. [Réseau — Winsock, AFD, TCP/IP, NDIS et I/O asynchrones](#17-network)
17. [Stockage — disques, partitions, volumes et I/O](#18-storage)
18. [SMP — Symmetric Multiprocessing](#19-smp)
19. [Memory Map — physique, virtuel et MMIO](#20-memory-map)
20. [Mais si Gaspard ? — Atelier NT-like](#21-mais-si-gaspard)
21. [Scénario transversal : IRQ → I/O → événement → scheduler](#14-transversal)
22. [Générer les SVG et approfondir](#15-outils)

<a id="01-object-manager"></a>

## Object Manager (Ob) : identité, handles et durée de vie

**Problème technique.** Comment partager une ressource entre processus sans exposer un pointeur noyau, tout en maîtrisant sa durée de vie et les droits de chacun ?

**Théorie.** Un objet Executive possède un en-tête (OBJECT_HEADER), un corps typé et éventuellement un nom. OBJECT_TYPE définit le comportement du type. Un HANDLE est une entrée de table, pas une adresse : elle porte notamment l'accès accordé. PointerCount protège les références noyau ; HandleCount compte les handles ouverts. La fermeture d'un handle et la destruction de l'objet sont donc distinctes. Les objets nommés sont résolus dans l'espace de noms NT, les objets dispatcher (KEVENT, KMUTANT...) possèdent en plus un état d'attente.

**Structures à inspecter :** `OBJECT_HEADER, OBJECT_TYPE, HANDLE_TABLE, HANDLE_TABLE_ENTRY, OBJECT_ATTRIBUTES, ACCESS_STATE`.

**Sources :** [ob/obcreate.c](WRK-v1.2/base/ntos/ob/obcreate.c) · [ob/obinsert.c](WRK-v1.2/base/ntos/ob/obinsert.c) · [ob/obref.c](WRK-v1.2/base/ntos/ob/obref.c) · [ob/obhandle.c](WRK-v1.2/base/ntos/ob/obhandle.c) · [ob/obclose.c](WRK-v1.2/base/ntos/ob/obclose.c) · [ex/handle.c](WRK-v1.2/base/ntos/ex/handle.c) · [ob/obwait.c](WRK-v1.2/base/ntos/ob/obwait.c) · [ex/event.c](WRK-v1.2/base/ntos/ex/event.c).

### Arborescence haut niveau → bas niveau (sélection)

```text
NtCreateEvent
├── ObCreateObject
│   ├── ObpCaptureObjectCreateInformation
│   ├── ObpAllocateObject
│   └── ObpReleaseObjectCreateInformation
├── KeInitializeEvent
└── ObInsertObject
    ├── SeCreateAccessState
    ├── ObpLookupObjectName
    ├── ObAssignSecurity
    ├── ObpCreateHandle
    └── ObpCreateUnnamedHandle
ObReferenceObjectByHandle
├── ExMapHandleToPointerEx
├── SeComputeDeniedAccesses
├── ObpIncrPointerCount
└── ExUnlockHandleTableEntry
ObDereferenceObject
└── Réduction des références [concept / à vérifier : durée de vie]
```

### Graphe Graphviz — 01-object-manager

```dot
digraph nt_01_object_manager {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "NtCreateEvent" [fillcolor="#DBEAFE", penwidth=2];
  "ObReferenceObjectByHandle" [fillcolor="#DBEAFE", penwidth=2];
  "ObDereferenceObject" [fillcolor="#DBEAFE", penwidth=2];
  "NtCreateEvent" -> "ObCreateObject";
  "NtCreateEvent" -> "KeInitializeEvent";
  "NtCreateEvent" -> "ObInsertObject";
  "ObCreateObject" -> "ObpCaptureObjectCreateInformation";
  "ObCreateObject" -> "ObpAllocateObject";
  "ObCreateObject" -> "ObpReleaseObjectCreateInformation";
  "ObInsertObject" -> "SeCreateAccessState";
  "ObInsertObject" -> "ObpLookupObjectName";
  "ObInsertObject" -> "ObAssignSecurity";
  "ObInsertObject" -> "ObpCreateHandle";
  "ObInsertObject" -> "ObpCreateUnnamedHandle";
  "ObReferenceObjectByHandle" -> "ExMapHandleToPointerEx";
  "ObReferenceObjectByHandle" -> "SeComputeDeniedAccesses";
  "ObReferenceObjectByHandle" -> "ObpIncrPointerCount";
  "ObReferenceObjectByHandle" -> "ExUnlockHandleTableEntry";
  "ObDereferenceObject" -> "Réduction des références" [style=dotted, color="#64748B", label="concept / à vérifier : durée de vie"];
}
```

**Gestion des événements.** Lors de NtSetEvent ou NtWaitForSingleObject, Ob traduit le handle en objet référencé. Le signal est manipulé par Ke, et non par Ob. Le droit EVENT_MODIFY_STATE ou SYNCHRONIZE est distinct de la possession du handle.

**Invariants et pièges.** Une référence obtenue doit être relâchée ; l'accès doit être vérifié avec le mode d'origine ; ne pas assimiler fermeture, suppression de nom et libération mémoire.

**Exercice de lecture.** Suivre NtCreateEvent puis NtSetEvent et repérer le point où le handle devient PKEVENT ; comparer les chemins nommés et anonymes d'ObInsertObject.

---

<a id="02-boot"></a>

## Boot process : initialiser le noyau sans dépendances circulaires

**Problème technique.** Comment construire les allocateurs, les tables CPU et les gestionnaires alors que le système n'est pas encore opérationnel ?

**Théorie.** Le firmware et le chargeur historique NTLDR sont extérieurs au WRK. Le chargeur fournit notamment LOADER_PARAMETER_BLOCK. Le noyau initialise d'abord les structures indispensables (PCR/PRCB, tables, mémoire, Executive), puis effectue une phase 1 plus riche dans un thread système : autres processeurs, cache, I/O, sécurité et démarrage du premier processus utilisateur. Les branches x86 et amd64 diffèrent ; le graphe suit amd64. L'ordre des branches dans le dessin n'est pas une chronologie exacte.

**Structures à inspecter :** `LOADER_PARAMETER_BLOCK, KPCR, KPRCB, KPROCESS, KTHREAD`.

**Sources :** [ke/amd64/start.asm](WRK-v1.2/base/ntos/ke/amd64/start.asm) · [ke/amd64/initkr.c](WRK-v1.2/base/ntos/ke/amd64/initkr.c) · [init/initos.c](WRK-v1.2/base/ntos/init/initos.c) · [ex/exinit.c](WRK-v1.2/base/ntos/ex/exinit.c) · [io/iomgr/ioinit.c](WRK-v1.2/base/ntos/io/iomgr/ioinit.c) · [ke/kiinit.c](WRK-v1.2/base/ntos/ke/kiinit.c).

### Avant le noyau : inventaire de ce que NTLDR recherche et prépare

Le chargeur historique NT 5.2 doit résoudre deux problèmes avant de transférer le contrôle : trouver **les fichiers nécessaires au démarrage** sans disposer des pilotes NT initialisés, et transformer les renseignements du firmware en **structures immédiatement lisibles par le noyau**. Il ne faut donc pas confondre la recherche d'un fichier, l'interrogation du matériel, le chargement d'une image PE et l'initialisation d'un pilote.

**Attention au périmètre :** NTLDR et NTDETECT.COM ne sont pas fournis en source par le WRK. L'inventaire ci-dessous combine la documentation historique de Windows XP/Server 2003 et les champs/consommateurs observables dans WRK v1.2. L'ordre est celui d'un inventaire de dépendances, pas une trace exacte des appels internes de NTLDR. Le démarrage de Windows récent (BOOTMGR, BCD, WINLOAD, UEFI) est hors périmètre.

#### Fichiers et configuration sur disque

La partition *système* contient les fichiers d'amorçage ; la partition *de démarrage* au sens de la terminologie NT contient le répertoire Windows sélectionné. Elles peuvent être différentes. Les chemins ci-dessous sont relatifs à la partition concernée : `%SystemRoot%` désigne le répertoire Windows sélectionné, pas nécessairement `C:\Windows`.

| Ce que NTLDR recherche ou exploite | Emplacement / exemple | Résultat pour le noyau |
|---|---|---|
| Configuration de démarrage | `\boot.ini` sur la partition système | Entrée choisie (chemin ARC du volume et du répertoire NT), options telles que `/DEBUG`, `/SAFEBOOT`, `/PAE` ; chemin et options dans le bloc. |
| Programme de détection matérielle | `\ntdetect.com` | Informations de base du BIOS sur le matériel ; elles participent à la configuration ARC. |
| Accès au disque non assuré par le BIOS, si nécessaire | `\ntbootdd.sys`, cas de certains contrôleurs SCSI | Permet au chargeur d'accéder au volume de Windows ; ce fichier auxiliaire n'est pas à assimiler à tous les pilotes boot-start. |
| Image du noyau | `%SystemRoot%\System32\ntoskrnl.exe`, ou variante compatible / fichier désigné par `/KERNEL=` | Image PE en mémoire, adresse de base, taille et point d'entrée ; première entrée de `LoadOrderListHead` attendue par l'Executive. |
| HAL appropriée | `%SystemRoot%\System32\hal.dll`, ou `/HAL=` | Image de HAL compatible avec le noyau et la plateforme, enregistrée dans la liste des modules chargés. |
| Modules dont dépendent les images noyau | Par exemple `bootvid.dll` et `kdcom.dll` pour les versions concernées de NT 5.x ; les imports des images déterminent les besoins | Autres entrées de chargement, selon l'image et le build. |
| Ruche SYSTEM | `%SystemRoot%\System32\Config\SYSTEM` | Image mémoire dans `RegistryBase` / `RegistryLength` ; fournit la configuration de démarrage, notamment la sélection des pilotes. |
| Pilotes boot-start et pilote du système de fichiers du volume de démarrage | `%SystemRoot%\System32\drivers\*.sys` ou chemin fourni par la configuration du service | Images PE chargées, `BootDriverListHead` reliée à `LoadOrderListHead`. Exemples selon la machine : pilotes de contrôleur de stockage, disque/volume, système de fichiers. |
| Tables linguistiques NLS | Fichiers `.nls` correspondant à la configuration ; par exemple des tables de pages de code `c_1252.nls`, `c_437.nls` | Adresses des tables ANSI, OEM et de casse Unicode dans `NlsData`. Les noms exacts dépendent de la configuration ; le WRK confirme les tables reçues et non le choix de fichiers par NTLDR. |
| Police OEM | Une police de la configuration système, par exemple `vgaoem.fon` | `OemFontFile` ; données distinctes des modules PE. |
| Données conditionnelles | Démarrage réseau PXE, installation texte, console série, données de firmware ou de compatibilité | Structures supplémentaires via `Extension` ou `SetupLoaderBlock` ; non requises universellement. |

L'exécutable `ntldr` lui-même a déjà été lancé par le code d'amorçage : ce n'est pas une image que NTLDR cherche pour transmettre au noyau. Il n'est pas non plus nécessaire de charger à ce stade toutes les ruches du registre, tous les services Windows ou les programmes utilisateur. `smss.exe` (Session Manager) appartient à l'initialisation ultérieure du noyau et de l'Executive ; voir [initos.c](WRK-v1.2/base/ntos/init/initos.c#L1600-L1606).

Repères historiques : [Microsoft Learn — configuration Boot.ini (KB 323427)](https://learn.microsoft.com/en-us/troubleshoot/windows-server/setup-upgrade-and-drivers/manually-edit-boot-file), [options du chargeur (KB 833721)](https://learn.microsoft.com/en-us/troubleshoot/windows-server/performance/switch-options-for-boot-files) et [Windows Internals, 4e édition — chapitre 5, Boot Process](https://flylib.com/books/en/4.491.1.46/1/) ; voir aussi le [chapitre 2 sur les dépendances PE du noyau et de la HAL](https://flylib.com/books/en/4.491.1.28/1/). Pour les exemples de fichiers linguistiques, voir les [valeurs de registre NLS CodePage](https://winreg-kb.readthedocs.io/en/latest/sources/system-keys/Codepage.html).

#### Quels renseignements cherche-t-il dans le firmware et la machine ?

| Famille d'informations | Renseignements utiles | Représentation WRK transmise |
|---|---|---|
| Mémoire physique | Plages présentes, disponibles, occupées, réservées au firmware ou défectueuses ; réservations des images, piles et tables chargées | `MemoryDescriptorListHead`, chaque entrée donne un PFN de départ, un nombre de pages et un type d'occupation. |
| Matériel de base | Informations BIOS recueillies par NTDETECT : bus, contrôleurs, disques, périphériques d'entrée/sortie, affichage ; autres renseignements disponibles selon la plateforme | Arbre `ConfigurationRoot`, `CONFIGURATION_COMPONENT_DATA` et `CONFIGURATION_COMPONENT`. |
| Périphériques et volumes d'amorçage | Identification du disque et de la partition, noms ARC, signature et somme de contrôle du disque | `ArcBootDeviceName`, `ArcHalDeviceName`, `NtBootPathName`, `NtHalPathName`, `ARC_DISK_INFORMATION` / `ARC_DISK_SIGNATURE`. |
| Firmware et profil matériel | Données d'identification SMBIOS, profil de station d'accueil, localisations firmware ; éventuelles tables ACPI de remplacement | `Extension->SMBiosEPSHeader`, `Profile`, `FirmwareDescriptorListHead`, `AcpiTable` / `AcpiTableSize`. |
| Terminal / démarrage réseau | Paramètres de console sans écran, résultats PXE (DHCP ACK, réponse BINL) selon le mode de démarrage | `HEADLESS_LOADER_BLOCK`, `NETWORK_LOADER_BLOCK`. |
| Environnement CPU | Adresses virtuelles accessibles des images et données, espace de pile initial, environnement processeur compatible avec l'image cible | Contexte processeur préparé, `KernelStack` et champs de démarrage du `LOADER_PARAMETER_BLOCK` ; certains sont complétés par Ke. |

La carte mémoire NT n'est **pas une simple copie brute d'une carte BIOS E820** : elle décrit aussi les allocations effectuées pour amorcer le noyau. Le bloc ne présente pas de champ contenant directement les valeurs de CR3, GDTR ou IDTR ; ce contexte matériel est préparé séparément et le noyau initialise ensuite ses propres structures. Les mécanismes de découverte précis (interruptions BIOS, algorithme de parcours des tables ACPI, etc.) ne peuvent pas être établis à partir du seul WRK.

#### Comment la ruche SYSTEM désigne les pilotes à charger

Le registre sur disque est lu avant la création des objets du registre du noyau. Le chargeur doit déterminer le Control Set applicable (`Select\Default` ou `LastKnownGood` selon le démarrage), puis exploiter les services de ce Control Set, représenté ici par `ControlSetNNN`.

| Donnée du registre | Pourquoi elle compte |
|---|---|
| `Select\Default`, `Select\LastKnownGood`, `Select\Current` | Identification du Control Set choisi ; ne pas supposer que `CurrentControlSet` est déjà un objet/lien opérationnel. |
| `ControlSetNNN\Services\<service>\Start` = `0` (BootLoad / SERVICE_BOOT_START) | Candidat au préchargement. `Start=1` correspond au démarrage système, traité ensuite par le noyau, et ne suffit pas à classer un pilote boot-start. |
| `ImagePath` | Détermine le fichier du pilote ; le code WRK construit à défaut `System32\Drivers\<service>.sys`. |
| `Group`, `Tag` | Informations de classement des pilotes. |
| `Control\ServiceGroupOrder\List` et `Control\GroupOrderList` | Ordre des groupes et priorité des tags au sein d'un groupe. |
| `ErrorControl` | Politique d'importance/traitement d'erreur de chargement ; le système de fichiers de démarrage peut être ajouté explicitement avec importance critique. |

Cette logique peut être étudiée dans les helpers présents dans [config/cmboot.c](WRK-v1.2/base/ntos/config/cmboot.c) : `CmpFindControlSet`, `CmpFindDrivers`, `CmpAddDriverToList`, `CmpSortDriverList` et `CmpResolveDriverDependencies`. Voir notamment [sélection des services et du système de fichiers](WRK-v1.2/base/ntos/config/cmboot.c#L625-L665), [résolution d'ImagePath](WRK-v1.2/base/ntos/config/cmboot.c#L865-L922) et [sélection du Control Set](WRK-v1.2/base/ntos/config/cmboot.c#L1524-L1554). Le code de [CmGetSystemDriverList](WRK-v1.2/base/ntos/config/cmsysini.c#L1830-L1887) précise qu'il réutilise la logique du chargeur, mais l'appel observable ici porte sur `SystemLoad`. Il ne s'agit pas d'une trace de la fonction d'entrée de NTLDR.

Exemple de dépendance circulaire : si le noyau devait lire le système de fichiers de son volume pour y retrouver le pilote nécessaire à la lecture de ce même volume, il ne pourrait pas démarrer. Les images requises doivent donc être disponibles en mémoire au préalable.

### Déclarations C annotées du contrat NTLDR → noyau (WRK v1.2)

Les déclarations suivantes sont des transcriptions pédagogiques des types Microsoft du WRK v1.2 : noms, types et ordre des membres ont été contrôlés dans les headers, commentaires français rédigés pour ce guide le 17 décembre 2026 ; variantes non pertinentes et certains alias auxiliaires signalés/omis. Elles sont présentées séparément, sans corps de fonctions ni reproduction de headers entiers. Référence et attribution : Microsoft Corporation, [Windows Research Kernel Source Code License](https://github.com/gcourchinoux/Windows-Research-Kernel-WRK-/blob/master/LICENSE.txt), version du 5 décembre 2008. Ce sont des déclarations d'étude, pas un header de compilation autonome ; les types dépendants, conventions d'alignement et macros du build original restent nécessaires.

#### LOADER_PARAMETER_BLOCK : structure racine

Le pointeur reçu par le noyau désigne ce bloc. Ce n'est pas une copie plate : les pointeurs conduisent à d'autres blocs mémoire et les trois premières listes sont des listes à maillons intrusifs.

Source : [public/internal/base/inc/arc.h](WRK-v1.2/public/internal/base/inc/arc.h#L344-L373).

```c
typedef struct _LOADER_PARAMETER_BLOCK {
    LIST_ENTRY LoadOrderListHead;         // Modules noyau déjà chargés
    LIST_ENTRY MemoryDescriptorListHead;  // Plages de pages physiques
    LIST_ENTRY BootDriverListHead;        // Sélection des pilotes de boot
    ULONG_PTR KernelStack;               // Adresse de pile de démarrage
    ULONG_PTR Prcb;                      // Adresse du bloc processeur
    ULONG_PTR Process;                   // Contexte du processus initial
    ULONG_PTR Thread;                    // Contexte du thread initial
    ULONG RegistryLength;                // Longueur de l'image du registre
    PVOID RegistryBase;                  // Adresse de l'image SYSTEM
    PCONFIGURATION_COMPONENT_DATA ConfigurationRoot; // Arbre ARC
    PCHAR ArcBootDeviceName;             // Périphérique de Windows
    PCHAR ArcHalDeviceName;              // Périphérique chargeur/HAL
    PCHAR NtBootPathName;                // Chemin du répertoire Windows
    PCHAR NtHalPathName;                 // Chemin associé au chargeur/HAL
    PCHAR LoadOptions;                   // Options de démarrage
    PNLS_DATA_BLOCK NlsData;              // Tables linguistiques
    PARC_DISK_INFORMATION ArcDiskInformation; // Identification des disques
    PVOID OemFontFile;                   // Image de police OEM
    struct _SETUP_LOADER_BLOCK *SetupLoaderBlock; // Données d'installation
    PLOADER_PARAMETER_EXTENSION Extension; // Données additionnelles
    union {
        I386_LOADER_BLOCK I386;           // Partie spécifique plateforme
    } u;
} LOADER_PARAMETER_BLOCK, *PLOADER_PARAMETER_BLOCK;
```

Sur amd64, [KiSystemStartup](WRK-v1.2/base/ntos/ke/amd64/start.asm#L95-L119) reçoit le pointeur dans `RCX` et le place dans `KeLoaderBlock`. Attention : `Process`, `Thread` et `Prcb` peuvent être renseignés par le noyau lui-même, et ne désignent pas des processus utilisateur déjà créés par NTLDR.

#### LIST_ENTRY et UNICODE_STRING : briques communes

Source : [public/sdk/inc/ntdef.h — LIST_ENTRY](WRK-v1.2/public/sdk/inc/ntdef.h#L1084-L1087) et [UNICODE_STRING](WRK-v1.2/public/sdk/inc/ntdef.h#L1043-L1052). Variante C, alias auxiliaires et branche MIDL non représentés.

```c
typedef struct _LIST_ENTRY {
    struct _LIST_ENTRY *Flink; // Maillon suivant
    struct _LIST_ENTRY *Blink; // Maillon précédent
} LIST_ENTRY, *PLIST_ENTRY;
```

```c
typedef struct _UNICODE_STRING {
    USHORT Length;        // Nombre d'octets significatifs
    USHORT MaximumLength; // Capacité du tampon en octets
    PWSTR Buffer;         // Adresse du texte UTF-16
} UNICODE_STRING, *PUNICODE_STRING;
```

À la différence d'un tableau de pointeurs, la liste contient des maillons inclus dans les objets. `CONTAINING_RECORD` reconstitue l'adresse de l'objet contenant le maillon. Une chaîne `UNICODE_STRING` est comptée en octets et n'est pas forcément terminée par un zéro.

#### MEMORY_ALLOCATION_DESCRIPTOR : chaque plage physique

Source : [arc.h](WRK-v1.2/public/internal/base/inc/arc.h#L216-L221).

```c
typedef struct _MEMORY_ALLOCATION_DESCRIPTOR {
    LIST_ENTRY ListEntry;       // Maillon de MemoryDescriptorListHead
    TYPE_OF_MEMORY MemoryType;  // Utilisation de cette plage
    ULONG BasePage;             // Premier PFN, pas une adresse en octets
    ULONG PageCount;            // Nombre de pages contiguës
} MEMORY_ALLOCATION_DESCRIPTOR, *PMEMORY_ALLOCATION_DESCRIPTOR;
```

Au sein du même header, `MEMORY_DESCRIPTOR` de l'interface ARC est un descripteur simple, sans maillon de liste. Le type `MEMORY_TYPE` sert également de base aux premières valeurs de `TYPE_OF_MEMORY`. Voir [déclarations ARC](WRK-v1.2/public/internal/base/inc/arc.h#L129-L146).

```c
typedef enum _MEMORY_TYPE {
    MemoryExceptionBlock,     // Zone d'exceptions
    MemorySystemBlock,        // Zone système
    MemoryFree,               // Disponible
    MemoryBad,                // Défectueuse
    MemoryLoadedProgram,      // Programme chargé
    MemoryFirmwareTemporary,  // Occupation firmware temporaire
    MemoryFirmwarePermanent,  // Occupation firmware permanente
    MemoryFreeContiguous,
    MemorySpecialMemory,
    MemoryMaximum             // Borne
} MEMORY_TYPE;
```

```c
typedef struct _MEMORY_DESCRIPTOR {
    MEMORY_TYPE MemoryType; // Catégorie ARC
    ULONG BasePage;         // PFN de départ
    ULONG PageCount;        // Longueur en pages
} MEMORY_DESCRIPTOR, * FIRMWARE_PTR PMEMORY_DESCRIPTOR;
```

#### TYPE_OF_MEMORY : nature des plages

L'énumération de [arc.h](WRK-v1.2/public/internal/base/inc/arc.h#L184-L214) est essentielle : le Memory Manager ne doit pas rendre libres des pages contenant par exemple le noyau ou des données permanentes du firmware.

```c
typedef enum _TYPE_OF_MEMORY {
    LoaderExceptionBlock = MemoryExceptionBlock,       // 0
    LoaderSystemBlock = MemorySystemBlock,
    LoaderFree = MemoryFree,                           // Pages disponibles
    LoaderBad = MemoryBad,                             // Pages défectueuses
    LoaderLoadedProgram = MemoryLoadedProgram,
    LoaderFirmwareTemporary = MemoryFirmwareTemporary,
    LoaderFirmwarePermanent = MemoryFirmwarePermanent,
    LoaderOsloaderHeap,        // Tas du chargeur
    LoaderOsloaderStack,       // Pile du chargeur
    LoaderSystemCode,          // Image du noyau
    LoaderHalCode,             // Image de la HAL
    LoaderBootDriver,          // Images des pilotes amorcés
    LoaderConsoleInDriver,
    LoaderConsoleOutDriver,
    LoaderStartupDpcStack,
    LoaderStartupKernelStack,
    LoaderStartupPanicStack,
    LoaderStartupPcrPage,
    LoaderStartupPdrPage,
    LoaderRegistryData,        // Image du registre
    LoaderMemoryData,
    LoaderNlsData,             // Tables NLS
    LoaderSpecialMemory,
    LoaderBBTMemory,
    LoaderReserve,
    LoaderXIPRom,              // Exécution depuis ROM (XIP)
    LoaderHALCachedMemory,
    LoaderLargePageFiller,
    LoaderMaximum              // Borne de l'énumération
} TYPE_OF_MEMORY;
```

Exemple : avec des pages de `0x1000` octets, `BasePage=0x100` et `PageCount=0x20` décrivent les adresses physiques de `0x100000` à `0x120000` exclu (128 Kio). `MiInitMachineDependent` parcourt ces descripteurs pour établir les limites et premières allocations de mémoire physique : [mm/amd64/initamd.c](WRK-v1.2/base/ntos/mm/amd64/initamd.c#L1290-L1350).

#### KLDR_DATA_TABLE_ENTRY : une image binaire déjà chargée

Source : [public/sdk/inc/ntldr.h](WRK-v1.2/public/sdk/inc/ntldr.h#L99-L119). Le préfixe K distingue ce type de `LDR_DATA_TABLE_ENTRY` utilisé dans d'autres contextes.

```c
typedef struct _KLDR_DATA_TABLE_ENTRY {
    LIST_ENTRY InLoadOrderLinks;   // Maillon de la liste des images
    PVOID ExceptionTable;          // Métadonnées de gestion des exceptions
    ULONG ExceptionTableSize;      // Taille de la table
    PVOID GpValue;                 // Valeur GP, dépendante de l'architecture
    PNON_PAGED_DEBUG_INFO NonPagedDebugInfo; // Informations de débogage
    PVOID DllBase;                 // Adresse de base virtuelle de l'image
    PVOID EntryPoint;              // Adresse de son point d'entrée
    ULONG SizeOfImage;             // Taille en mémoire
    UNICODE_STRING FullDllName;    // Nom/chemin complet
    UNICODE_STRING BaseDllName;    // Nom simple
    ULONG Flags;                   // État et attributs de chargement
    USHORT LoadCount;              // Compteur de chargement
    USHORT __Unused5;              // Champ réservé
    PVOID SectionPointer;         // Métadonnée de section
    ULONG CheckSum;                // Somme de contrôle de l'image
    PVOID LoadedImports;          // Références aux imports chargés
    PVOID PatchInformation;       // Métadonnée de correctifs
} KLDR_DATA_TABLE_ENTRY, *PKLDR_DATA_TABLE_ENTRY;
```

Le WRK passe de la liste du chargeur à sa liste résidente `PsLoadedModuleList` dans [MiInitializeLoadedModuleList](WRK-v1.2/base/ntos/mm/sysload.c#L7970-L8145). Cela n'implique pas que tous les champs sont déjà renseignés par NTLDR : le noyau initialise ou remplace ses propres métadonnées.

#### BOOT_DRIVER_LIST_ENTRY : sélectionner les pilotes qui seront initialisés

Source : [base/ntos/inc/cm.h](WRK-v1.2/base/ntos/inc/cm.h#L96-L101).

```c
typedef struct _BOOT_DRIVER_LIST_ENTRY {
    LIST_ENTRY Link;          // Maillon de BootDriverListHead
    UNICODE_STRING FilePath;  // Chemin du fichier .sys
    UNICODE_STRING RegistryPath; // Clé du service dans le registre
    PKLDR_DATA_TABLE_ENTRY LdrEntry; // Image noyau correspondante
} BOOT_DRIVER_LIST_ENTRY, *PBOOT_DRIVER_LIST_ENTRY;
```

Le pointeur `LdrEntry` est la liaison entre l'image PE chargée et sa sélection comme pilote à initialiser. L'I/O Manager appelle `IopInitializeBootDrivers` dans [ioinit.c](WRK-v1.2/base/ntos/io/iomgr/ioinit.c#L681-L703). C'est le noyau qui construit les objets et initialise les pilotes ; le chargeur a préparé leurs images et leur liste.

#### CONFIGURATION_COMPONENT et CONFIGURATION_COMPONENT_DATA

Sources : [arc.h — composant](WRK-v1.2/public/internal/base/inc/arc.h#L103-L114) et [arbre matériel](WRK-v1.2/public/internal/base/inc/arc.h#L152-L158).

```c
typedef struct _CONFIGURATION_COMPONENT {
    CONFIGURATION_CLASS Class;    // Famille : système, processeur, bus...
    CONFIGURATION_TYPE Type;      // Nature précise du composant
    DEVICE_FLAGS Flags;           // Indicateurs du périphérique
    USHORT Version;              // Version du format
    USHORT Revision;             // Révision
    ULONG Key;                   // Identifiant numérique du composant
    ULONG AffinityMask;          // Masque d'affinité
    ULONG ConfigurationDataLength; // Taille des données associées
    ULONG IdentifierLength;       // Taille de l'identifiant
    CHAR * FIRMWARE_PTR Identifier; // Identifiant texte
} CONFIGURATION_COMPONENT, * FIRMWARE_PTR PCONFIGURATION_COMPONENT;
```

```c
typedef struct _CONFIGURATION_COMPONENT_DATA {
    struct _CONFIGURATION_COMPONENT_DATA *Parent;  // Composant parent
    struct _CONFIGURATION_COMPONENT_DATA *Child;   // Premier enfant
    struct _CONFIGURATION_COMPONENT_DATA *Sibling; // Frère suivant
    CONFIGURATION_COMPONENT ComponentEntry;       // Description du nœud
    PVOID ConfigurationData;                      // Données propres au type
} CONFIGURATION_COMPONENT_DATA, *PCONFIGURATION_COMPONENT_DATA;
```

`CONFIGURATION_CLASS` distingue par exemple `AdapterClass`, `ControllerClass` et `PeripheralClass`. `CONFIGURATION_TYPE` précise `MultiFunctionAdapter`, `DiskController`, `DiskPeripheral`, `RealModeIrqRoutingTable`, `RealModePCIEnumeration`, etc. Voir les [deux énumérations complètes](WRK-v1.2/public/internal/base/inc/arc.h#L43-L99). `CmpInitializeHardwareConfiguration` convertit cet arbre en configuration du registre : [config/cmconfig.c](WRK-v1.2/base/ntos/config/cmconfig.c#L79-L205).

#### ARC_DISK_INFORMATION et ARC_DISK_SIGNATURE

Sources : [arc.h](WRK-v1.2/public/internal/base/inc/arc.h#L234-L248).

```c
typedef struct _ARC_DISK_INFORMATION {
    LIST_ENTRY DiskSignatures; // Tête de liste des disques
} ARC_DISK_INFORMATION, *PARC_DISK_INFORMATION;
```

```c
typedef struct _ARC_DISK_SIGNATURE {
    LIST_ENTRY ListEntry;         // Maillon de DiskSignatures
    ULONG Signature;              // Signature de disque
    PCHAR ArcName;                // Nom ARC connu du chargeur
    ULONG CheckSum;               // Somme de contrôle utilisée pour comparer le disque
    BOOLEAN ValidPartitionTable;  // Table de partitions valide
    BOOLEAN xInt13;               // Indicateur INT 13 étendu
    BOOLEAN IsGpt;                // Partitionnement GPT
    UCHAR Reserved;               // Réservé
    UCHAR GptSignature[16];        // Identifiant GPT sur 16 octets
} ARC_DISK_SIGNATURE, *PARC_DISK_SIGNATURE;
```

Le rapprochement de ces noms avec les périphériques exposés par les pilotes de disque est observable dans [IopCreateArcNamesDisk](WRK-v1.2/base/ntos/io/iomgr/ioinit.c#L1344-L1374). Les lettres DOS comme C: ne sont pas des identifiants firmware.

#### NLS_DATA_BLOCK : tables de conversion de caractères

Source : [arc.h](WRK-v1.2/public/internal/base/inc/arc.h#L228-L232).

```c
typedef struct _NLS_DATA_BLOCK {
    PVOID AnsiCodePageData;     // Table de la page de code ANSI
    PVOID OemCodePageData;      // Table de la page de code OEM
    PVOID UnicodeCaseTableData; // Table de correspondance de casse Unicode
} NLS_DATA_BLOCK, *PNLS_DATA_BLOCK;
```

[ExpInitializeExecutive](WRK-v1.2/base/ntos/init/initos.c#L414-L431) met en place les traductions dès l'initialisation puis [copie les données vers le pool noyau](WRK-v1.2/base/ntos/init/initos.c#L718-L761), afin de pouvoir abandonner les allocations du chargeur.

#### I386_LOADER_BLOCK : informations propres à l'architecture

Source : [arc.h](WRK-v1.2/public/internal/base/inc/arc.h#L250-L264). Malgré son nom, cette variante du header concerne à la fois x86 et amd64.

```c
typedef struct _I386_LOADER_BLOCK {
#if defined(_X86_) || defined(_AMD64_)
    PVOID CommonDataArea; // Zone de données commune
    ULONG MachineType;   // Indication de type de machine
    ULONG VirtualBias;   // Biais d'adressage virtuel initial
#else
    ULONG PlaceHolder;   // Variante non utilisée ici
#endif
} I386_LOADER_BLOCK, *PI386_LOADER_BLOCK;
```

#### PROFILE_PARAMETER_BLOCK : profil matériel

Source : [public/internal/base/inc/profiles.h](WRK-v1.2/public/internal/base/inc/profiles.h#L60-L69).

```c
typedef struct _PROFILE_PARAMETER_BLOCK {
    USHORT Status;       // État du profil
    USHORT Reserved;     // Réservé
    USHORT DockingState; // État d'amarrage
    USHORT Capabilities; // Capacités du profil matériel
    ULONG DockID;       // Identifiant de la station
    ULONG SerialNumber; // Numéro de série du profil d'amarrage
} PROFILE_PARAMETER_BLOCK;
```

#### LOADER_PARAMETER_EXTENSION : données complémentaires

Source : [arc.h](WRK-v1.2/public/internal/base/inc/arc.h#L266-L324).

```c
typedef struct _LOADER_PARAMETER_EXTENSION {
    ULONG Size;              // Taille de cette extension
    PROFILE_PARAMETER_BLOCK Profile; // Profil matériel inclus
    ULONG MajorVersion;      // Version majeure du chargeur/bloc
    ULONG MinorVersion;      // Version mineure
    PVOID InfFileImage;      // Données de compatibilité machine
    ULONG InfFileSize;
    PVOID TriageDumpBlock;    // Bloc de triage éventuel
    ULONG LoaderPagesSpanned; // Étendue VA non récupérable par Mm
    struct _HEADLESS_LOADER_BLOCK *HeadlessLoaderBlock;
    struct _SMBIOS_TABLE_HEADER *SMBiosEPSHeader; // Point d'entrée SMBIOS
    PVOID DrvDBImage;         // Base de compatibilité pilotes
    ULONG DrvDBSize;
    struct _NETWORK_LOADER_BLOCK *NetworkLoaderBlock; // PXE
#if defined(_X86_)
    PUCHAR HalpIRQLToTPR;     // Correspondance IRQL -> TPR (HAL)
    PUCHAR HalpVectorToIRQL;  // Correspondance vecteur -> IRQL
#endif
    LIST_ENTRY FirmwareDescriptorListHead; // Localisations firmware
    PVOID AcpiTable;          // Tables ACPI de remplacement, si présentes
    ULONG AcpiTableSize;      // Taille en octets
} LOADER_PARAMETER_EXTENSION, *PLOADER_PARAMETER_EXTENSION;
```

La taille de cette extension est importante pour la compatibilité des versions. Par exemple, [CmInitSystem1](WRK-v1.2/base/ntos/config/cmsysini.c#L664-L673) contrôle que le champ réseau existe dans le bloc et que son pointeur n'est pas nul avant son utilisation.

#### NETWORK_LOADER_BLOCK : démarrage réseau PXE

Source : [arc.h](WRK-v1.2/public/internal/base/inc/arc.h#L330-L342).

```c
typedef struct _NETWORK_LOADER_BLOCK {
    PUCHAR DHCPServerACK;          // Image binaire du paquet DHCP ACK
    ULONG DHCPServerACKLength;    // Longueur en octets
    PUCHAR BootServerReplyPacket;  // Image de la réponse BINL
    ULONG BootServerReplyPacketLength; // Longueur en octets
} NETWORK_LOADER_BLOCK, *PNETWORK_LOADER_BLOCK;
```

#### HEADLESS_LOADER_BLOCK : console sans écran

Source : [public/internal/base/inc/hdlsblk.h](WRK-v1.2/public/internal/base/inc/hdlsblk.h#L27-L67).

```c
typedef struct _HEADLESS_LOADER_BLOCK {
    BOOLEAN UsedBiosSettings; // Paramètres dérivés du BIOS
    UCHAR DataBits;           // Bits de données
    UCHAR StopBits;           // Bits d'arrêt
    BOOLEAN Parity;           // Indication de parité
    ULONG BaudRate;           // Débit série
    ULONG PortNumber;         // Numéro de port
    PUCHAR PortAddress;       // Adresse du port
    USHORT PciDeviceId;       // Identifiant périphérique PCI
    USHORT PciVendorId;       // Identifiant constructeur
    UCHAR PciBusNumber;       // Bus
    UCHAR PciSlotNumber;      // Emplacement PCI
    UCHAR PciFunctionNumber;  // Fonction
    ULONG PciFlags;           // Indicateurs PCI
    GUID SystemGUID;          // Identifiant de la machine
    BOOLEAN IsMMIODevice;     // UART en MMIO plutôt qu'en espace I/O
    UCHAR TerminalType;       // Type de terminal (VT100, ANSI...)
} HEADLESS_LOADER_BLOCK, *PHEADLESS_LOADER_BLOCK;
```

#### SMBIOS_EPS_HEADER : point d'entrée des tables SMBIOS

L'extension désigne `struct _SMBIOS_TABLE_HEADER`, dont l'alias est `SMBIOS_EPS_HEADER`. La définition originale est compactée à un octet dans [base/ntos/inc/smbios.h](WRK-v1.2/base/ntos/inc/smbios.h#L60-L77). L'en-tête donne les métadonnées et la localisation des structures SMBIOS, et n'est pas lui-même l'inventaire complet.

```c
#pragma pack(push, 1)
typedef struct _SMBIOS_TABLE_HEADER {
    UCHAR Signature[4];           // Signature "_SM_"
    UCHAR Checksum;
    UCHAR Length;                 // Longueur du point d'entrée
    UCHAR MajorVersion;
    UCHAR MinorVersion;
    USHORT MaximumStructureSize;
    UCHAR EntryPointRevision;
    UCHAR Reserved[5];
    UCHAR Signature2[5];          // Signature "_DMI_"
    UCHAR IntermediateChecksum;
    USHORT StructureTableLength;  // Taille de la table
    ULONG StructureTableAddress;  // Adresse physique de la table
    USHORT NumberStructures;      // Nombre de structures
    UCHAR Revision;
} SMBIOS_EPS_HEADER, *PSMBIOS_EPS_HEADER;
#pragma pack(pop)
```

#### SETUP_LOADER_BLOCK : cas particulier de l'installation

Ce bloc est beaucoup plus volumineux et conditionnel. Il provient notamment du chargeur d'installation (SETUPLDR), pas nécessairement d'un boot NTLDR ordinaire. Extrait **partiel**, sans prétention de reproduire les offsets ni la taille de la structure complète :

```c
/* Champs sélectionnés, dans leur ordre d'origine. Ne pas compiler
 * cette représentation : des membres intermédiaires sont omis. */
struct _SETUP_LOADER_BLOCK {
    PCHAR ArcSetupDeviceName; // Support source de l'installation
    DETECTED_DEVICE VideoDevice;
    PDETECTED_DEVICE KeyboardDevices;
    DETECTED_DEVICE ComputerDevice;
    PDETECTED_DEVICE ScsiDevices;
    /* ... */
    PCHAR IniFile;         // Image de txtsetup.sif
    ULONG IniFileLength;
    PCHAR WinntSifFile;    // Configuration d'installation
    ULONG WinntSifFileLength;
    /* ... */
    ULONG Flags;           // Mode texte / démarrage distant, etc.
    /* ... */
};
```

La déclaration complète est consultable dans [public/internal/base/inc/setupblk.h](WRK-v1.2/public/internal/base/inc/setupblk.h#L401-L640). `ExpInitializeExecutive` analyse ses flags dans [initos.c](WRK-v1.2/base/ntos/init/initos.c#L312-L336).

### Synthèse du handoff, de NTLDR jusqu'au noyau

```text
Boot.ini + BIOS / NTDETECT
  ├─ chemins ARC + options               -> LoadOptions, Arc* / Nt*Path
  ├─ carte physique + réservations       -> MemoryDescriptorListHead
  └─ configuration matérielle           -> ConfigurationRoot, Extension

Ruche SYSTEM
  ├─ image mémoire                       -> RegistryBase / RegistryLength
  └─ services de démarrage               -> BootDriverListHead
                                             │ LdrEntry
Images PE noyau + HAL + pilotes           -> LoadOrderListHead

Tables NLS + éventuelles données spéciales -> NlsData, Extension, SetupLoaderBlock

                     LOADER_PARAMETER_BLOCK
                                │ pointeur
                                v
               KiSystemStartup (entrée du noyau)
                                │
                    ExpInitializeExecutive
                   /            |           \
                 Mm/Ke      Configuration    I/O
            PFN, modules       Manager     pilotes et volumes
                                │
                Phase 1 : MmFreeLoaderBlock
```

La phase 0 utilise les données du bloc pour construire les premières structures internes. La phase 1 les consomme encore, puis libère les allocations temporaires appropriées : [Phase1InitializationDiscard](WRK-v1.2/base/ntos/init/initos.c#L1604-L1624) et [MmFreeLoaderBlock](WRK-v1.2/base/ntos/mm/mminit.c#L2886-L2944). Les informations transférées ou préservées par le noyau ont une durée de vie indépendante du bloc initial. Pour approfondir les relations entre ces structures et leur utilisation effective, consulter le [chapitre complémentaire Bootloader — informations transmises](https://gcourchinoux.github.io/Windows-Research-Kernel-WRK-/chapters/22-bootloader-handoff/).

### Arborescence haut niveau → bas niveau (sélection)

```text
KiSystemStartup
├── KiInitializeBootStructures [ASM]
├── KiInitializeKernel [ASM]
│   ├── KiInitSystem
│   ├── KeInitializeProcess
│   ├── KeInitializeThread
│   └── ExpInitializeExecutive
│       ├── HalInitSystem
│       ├── ExInitSystem
│       ├── MmInitSystem
│       ├── ObInitSystem
│       ├── SeInitSystem
│       └── PsInitSystem
│           └── Phase1Initialization [concept / à vérifier : thread système / phase suivante]
│               ├── Phase1InitializationDiscard
│               │   ├── KeStartAllProcessors
│               │   ├── ObInitSystem (voir ailleurs)
│               │   ├── MmInitSystem (voir ailleurs)
│               │   ├── CcInitializeCacheManager
│               │   ├── IoInitSystem
│               │   ├── SeRmInitPhase1
│               │   ├── RtlCreateUserProcess
│               │   └── ZwResumeThread
│               └── MmZeroPageThread
└── KiIdleLoop [ASM]
NTLDR (hors WRK)
└── KiSystemStartup [concept / à vérifier : transfert de contrôle] (voir ailleurs)
```

### Graphe Graphviz — 02-boot

```dot
digraph nt_02_boot {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "KiSystemStartup" [fillcolor="#DBEAFE", penwidth=2];
  "NTLDR (hors WRK)" -> "KiSystemStartup" [style=dotted, color="#64748B", label="concept / à vérifier : transfert de contrôle"];
  "KiSystemStartup" -> "KiInitializeBootStructures" [color="#7C3AED", label="ASM"];
  "KiSystemStartup" -> "KiInitializeKernel" [color="#7C3AED", label="ASM"];
  "KiSystemStartup" -> "KiIdleLoop" [color="#7C3AED", label="ASM"];
  "KiInitializeKernel" -> "KiInitSystem";
  "KiInitializeKernel" -> "KeInitializeProcess";
  "KiInitializeKernel" -> "KeInitializeThread";
  "KiInitializeKernel" -> "ExpInitializeExecutive";
  "ExpInitializeExecutive" -> "HalInitSystem";
  "ExpInitializeExecutive" -> "ExInitSystem";
  "ExpInitializeExecutive" -> "MmInitSystem";
  "ExpInitializeExecutive" -> "ObInitSystem";
  "ExpInitializeExecutive" -> "SeInitSystem";
  "ExpInitializeExecutive" -> "PsInitSystem";
  "PsInitSystem" -> "Phase1Initialization" [style=dotted, color="#64748B", label="concept / à vérifier : thread système / phase suivante"];
  "Phase1Initialization" -> "Phase1InitializationDiscard";
  "Phase1Initialization" -> "MmZeroPageThread";
  "Phase1InitializationDiscard" -> "KeStartAllProcessors";
  "Phase1InitializationDiscard" -> "ObInitSystem";
  "Phase1InitializationDiscard" -> "MmInitSystem";
  "Phase1InitializationDiscard" -> "CcInitializeCacheManager";
  "Phase1InitializationDiscard" -> "IoInitSystem";
  "Phase1InitializationDiscard" -> "SeRmInitPhase1";
  "Phase1InitializationDiscard" -> "RtlCreateUserProcess";
  "Phase1InitializationDiscard" -> "ZwResumeThread";
}
```

**Gestion des événements.** Les phases changent les capacités disponibles. Les threads et événements ne sont utilisables qu'après initialisation des sous-systèmes requis. Phase1Initialization poursuit ensuite vers MmZeroPageThread.

**Invariants et pièges.** Distinguer code INIT libérable après démarrage et code résident ; ne pas supposer que toutes les API sont déjà disponibles en phase 0.

**Exercice de lecture.** Dans initos.c, relever l'ordre effectif des appels, les arguments Phase et les tests de retour ; identifier le démarrage du processus utilisateur.

---

<a id="22-bootloader-handoff"></a>

## Bootloader : informations transmises au noyau et structures WRK

**Problème technique.** Comment le noyau sait-il quelles pages physiques sont disponibles, où se trouvent ses propres images et ses premiers pilotes, quelle ruche du registre utiliser et sur quel volume Windows a démarré, avant même que ses gestionnaires de mémoire et d'I/O soient prêts ?

**Périmètre.** Le WRK v1.2 correspond à NT 5.2 (x86 et amd64), à l'époque de NTLDR. Le chargeur OS n'est pas fourni en source : nous étudions le contrat de transmission à partir des définitions et du code **récepteur** dans WRK, pas l'implémentation du chargeur. Ne pas transposer ces structures aux chargeurs UEFI/Windows modernes. Les données décrites ici ne sont ni une structure E820 brute ni des tables de pages ni le PEB d'un processus utilisateur.

### Du firmware au point d'entrée du noyau

Le chargeur prépare un environnement permettant au noyau de commencer à s'exécuter : images PE chargées, informations sur la mémoire et le matériel, paramètres de démarrage et contexte initial du processeur. Il lui remet un pointeur de type `PLOADER_PARAMETER_BLOCK`. Ce bloc est une structure C en mémoire contenant elle-même des pointeurs et trois têtes de listes doublement chaînées ; ce n'est pas un fichier sérialisé autonome.

Sur **amd64**, la réception est visible dans [ke/amd64/start.asm, KiSystemStartup](WRK-v1.2/base/ntos/ke/amd64/start.asm#L95-L119) : `RCX` contient l'adresse du bloc et l'assembleur la conserve dans `KeLoaderBlock`. Le noyau choisit un PRCB initial si le champ `Prcb` vaut zéro. Plus loin, il passe ce bloc à `KiInitializeBootStructures`, puis à `KdInitSystem` et `KiInitializeKernel` ([suite du code assembleur](WRK-v1.2/base/ntos/ke/amd64/start.asm#L195-L245)).

Dans [ke/amd64/initkr.c](WRK-v1.2/base/ntos/ke/amd64/initkr.c#L829-L864), `KiInitializeBootStructures` renseigne `Process` et `Thread` pour le processeur 0 avec ses propres structures statiques `KiInitialProcess` et `KiInitialThread`. `KernelStack` est utilisé pour initialiser la pile DPC du PRCB. Le bloc n'est donc pas immuable, et ces champs ne constituent pas une liste des processus déjà créés par le chargeur. Dans les deux architectures, `KiInitializeKernel` transmet ensuite le bloc à `ExpInitializeExecutive` ; voir également la variante [x86 kernlini.c](WRK-v1.2/base/ntos/ke/i386/kernlini.c#L880-L888). Les conventions d'appel et le contexte processeur ne sont pas identiques sur les deux architectures.

### LOADER_PARAMETER_BLOCK : racine du contrat de démarrage

La définition de référence est [arc.h — LOADER_PARAMETER_BLOCK](WRK-v1.2/public/internal/base/inc/arc.h#L344-L373). Les champs ci-dessous sont regroupés par fonction, et non par ordre ou offset dans le binaire.

| Champ(s) du bloc | Type WRK | Information transmise / utilisation |
|---|---|---|
| `LoadOrderListHead` | `LIST_ENTRY` | Images noyau, HAL et autres modules déjà chargés ; entrées `KLDR_DATA_TABLE_ENTRY`. |
| `MemoryDescriptorListHead` | `LIST_ENTRY` | Plages de pages physiques et leur affectation ; entrées `MEMORY_ALLOCATION_DESCRIPTOR`. |
| `BootDriverListHead` | `LIST_ENTRY` | Pilotes nécessaires au démarrage ; entrées `BOOT_DRIVER_LIST_ENTRY`. |
| `KernelStack`, `Prcb`, `Process`, `Thread` | `ULONG_PTR` | Adresses liées au contexte de démarrage d'un processeur ; certains champs sont renseignés ou modifiés par le noyau. |
| `RegistryLength`, `RegistryBase` | `ULONG`, `PVOID` | Longueur et adresse de l'image mémoire du registre SYSTEM. |
| `ConfigurationRoot` | `PCONFIGURATION_COMPONENT_DATA` | Racine de l'arbre de configuration matérielle au format ARC. |
| `ArcBootDeviceName`, `ArcHalDeviceName` | `PCHAR` | Noms ARC des périphériques utilisés pour le système d'exploitation et pour le chargeur/HAL. |
| `NtBootPathName`, `NtHalPathName` | `PCHAR` | Chemins correspondants sur ces périphériques. |
| `LoadOptions` | `PCHAR` | Chaîne des options de démarrage ; traitée notamment par l'Executive, Ke et Mm. |
| `NlsData` | `PNLS_DATA_BLOCK` | Tables de conversion de caractères et de casse Unicode. |
| `ArcDiskInformation` | `PARC_DISK_INFORMATION` | Liste des signatures et noms ARC des disques. |
| `OemFontFile` | `PVOID` | Pointeur associé à la police OEM. |
| `SetupLoaderBlock` | `struct _SETUP_LOADER_BLOCK *` | Informations supplémentaires propres à l'installation et à certains démarrages réseau. |
| `Extension` | `PLOADER_PARAMETER_EXTENSION` | Données complémentaires : version, profil, firmware, réseau, etc. |
| `u.I386` | `I386_LOADER_BLOCK` | Champs dépendants de la plateforme : `CommonDataArea`, `MachineType`, `VirtualBias` sous x86/amd64 dans ce header. |

### Graphe Graphviz — carte des données transmises

Ce graphe représente des **relations de données** (listes, champs et pointeurs), pas des appels entre fonctions ni une disposition exacte en mémoire. Les nœuds de liste sont regroupés ; une tête de liste peut être vide et certaines extensions sont optionnelles.

```dot
digraph nt_22_bootloader_handoff {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.24, ranksep=0.65];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "LPB" [label="LOADER_PARAMETER_BLOCK", fillcolor="#DBEAFE", penwidth=2];
  "NTLDR" [label="Chargeur OS\n(hors WRK)", style="rounded,dashed", fillcolor="white"];
  "NTLDR" -> "LPB" [style=dotted, label="transmet un pointeur"];
  "LPB" -> "KLDR_DATA_TABLE_ENTRY" [label="LoadOrderListHead"];
  "LPB" -> "MEMORY_ALLOCATION_DESCRIPTOR" [label="MemoryDescriptorListHead"];
  "LPB" -> "BOOT_DRIVER_LIST_ENTRY" [label="BootDriverListHead"];
  "BOOT_DRIVER_LIST_ENTRY" -> "KLDR_DATA_TABLE_ENTRY" [label="LdrEntry"];
  "LPB" -> "SYSTEM hive" [label="RegistryBase / Length"];
  "LPB" -> "CONFIGURATION_COMPONENT_DATA" [label="ConfigurationRoot"];
  "LPB" -> "NLS_DATA_BLOCK" [label="NlsData"];
  "LPB" -> "ARC_DISK_INFORMATION" [label="ArcDiskInformation"];
  "ARC_DISK_INFORMATION" -> "ARC_DISK_SIGNATURE" [label="DiskSignatures"];
  "LPB" -> "SETUP_LOADER_BLOCK" [label="SetupLoaderBlock"];
  "LPB" -> "LOADER_PARAMETER_EXTENSION" [label="Extension"];
  "LPB" -> "Contexte CPU, chemins,\noptions et autres champs";
  "LOADER_PARAMETER_EXTENSION" -> "PROFILE_PARAMETER_BLOCK" [label="Profile (inclus)"];
  "LOADER_PARAMETER_EXTENSION" -> "HEADLESS_LOADER_BLOCK" [label="HeadlessLoaderBlock"];
  "LOADER_PARAMETER_EXTENSION" -> "NETWORK_LOADER_BLOCK" [label="NetworkLoaderBlock"];
  "LOADER_PARAMETER_EXTENSION" -> "SMBIOS, ACPI et autres données" [label="champs"];
}
```

### Carte de mémoire physique : MEMORY_ALLOCATION_DESCRIPTOR

Définition : [arc.h — TYPE_OF_MEMORY et MEMORY_ALLOCATION_DESCRIPTOR](WRK-v1.2/public/internal/base/inc/arc.h#L184-L221).

| Champ | Type | Signification |
|---|---|---|
| `ListEntry` | `LIST_ENTRY` | Maillon de la liste `MemoryDescriptorListHead`. |
| `MemoryType` | `TYPE_OF_MEMORY` | Catégorie d'utilisation de la plage de RAM au démarrage. |
| `BasePage` | `ULONG` | Numéro de la première page physique (PFN), pas une adresse en octets. |
| `PageCount` | `ULONG` | Nombre de pages contiguës décrites. |

Une plage est décrite par l'intervalle de PFN semi-ouvert [BasePage, BasePage + PageCount). Pour des pages de 4 Kio (0x1000 octets, exemple x86/amd64), `BasePage = 0x100` et `PageCount = 0x20` décrivent 128 Kio de RAM physique de 0x100000 à 0x120000 exclu. Effectuer les multiplications et additions dans un type assez large lorsque les pages peuvent être au-dessus de 4 Gio.

| Exemples de valeurs de `TYPE_OF_MEMORY` | Rôle |
|---|---|
| `LoaderFree`, `LoaderBad` | Pages disponibles ou défectueuses. |
| `LoaderFirmwareTemporary`, `LoaderFirmwarePermanent` | Mémoire firmware temporaire ou permanente, avec des règles de récupération différentes. |
| `LoaderLoadedProgram`, `LoaderOsloaderHeap`, `LoaderOsloaderStack` | Occupations liées au chargeur et à ses données de travail. |
| `LoaderSystemCode`, `LoaderHalCode`, `LoaderBootDriver` | Images noyau, HAL et pilotes amorcés. |
| `LoaderStartupDpcStack`, `LoaderStartupKernelStack`, `LoaderStartupPcrPage`, `LoaderStartupPdrPage` | Piles et structures/pages nécessaires à l'amorçage. |
| `LoaderRegistryData`, `LoaderNlsData` | Buffers de données transmis au noyau. |
| `LoaderSpecialMemory`, `LoaderReserve`, `LoaderXIPRom`, `LoaderHALCachedMemory` | Autres usages et réservations spécifiques. |

La définition `MEMORY_DESCRIPTOR` de l'interface ARC dans le même header possède trois champs (`MemoryType`, `BasePage`, `PageCount`), mais **pas** le maillon `ListEntry` : ne pas la confondre avec l'entrée NT de la liste du loader.

**Consommation réelle dans WRK.** `MmInitSystem(0, LoaderBlock)` appelle `MiInitMachineDependent`. Sur [amd64/initamd.c](WRK-v1.2/base/ntos/mm/amd64/initamd.c#L1290-L1350), le code parcourt la liste, calcule des bornes de mémoire physique et repère une plage utilisable pour les premières allocations. Il ne rend pas systématiquement toutes les pages présentes disponibles (par exemple, la mémoire firmware permanente et les pages défectueuses font l'objet de traitements distincts). Le Memory Manager met progressivement en place sa propre représentation de la mémoire, dont la base PFN. Voir également [i386/init386.c](WRK-v1.2/base/ntos/mm/i386/init386.c#L1033-L1048) et [mminit.c](WRK-v1.2/base/ntos/mm/mminit.c#L1389-L1405).

### Images chargées et pilotes boot-start : deux listes différentes

| Liste / structure | Champs significatifs | Question à laquelle elle répond |
|---|---|---|
| `LoadOrderListHead` → `KLDR_DATA_TABLE_ENTRY` | `InLoadOrderLinks`, `DllBase`, `EntryPoint`, `SizeOfImage`, `FullDllName`, `BaseDllName`, `Flags`, `LoadCount`, `CheckSum` | Quelles images sont déjà présentes en mémoire, à quelles adresses virtuelles et avec quelles métadonnées ? |
| `BootDriverListHead` → `BOOT_DRIVER_LIST_ENTRY` | `Link`, `FilePath`, `RegistryPath`, `LdrEntry` | Quel pilote fait partie de la sélection d'amorçage, d'où provient-il et à quelle entrée de module correspond-il ? |

Sources : [ntldr.h — KLDR_DATA_TABLE_ENTRY](WRK-v1.2/public/sdk/inc/ntldr.h#L99-L119) et [cm.h — BOOT_DRIVER_LIST_ENTRY](WRK-v1.2/base/ntos/inc/cm.h#L96-L101). `LdrEntry` pointe vers une entrée `KLDR_DATA_TABLE_ENTRY`, ce qui relie les deux listes. Cette entrée noyau ne doit pas être confondue avec `LDR_DATA_TABLE_ENTRY`, également défini dans ntldr.h.

Dans [initos.c](WRK-v1.2/base/ntos/init/initos.c#L503-L516), l'Executive suppose que l'image du noyau est la première entrée de `LoadOrderListHead` pour retrouver ses ressources. Dans [mm/sysload.c — MiInitializeLoadedModuleList](WRK-v1.2/base/ntos/mm/sysload.c#L7970-L8145), Mm reprend les entrées de chargement dans sa propre `PsLoadedModuleList`. Enfin, [io/iomgr/ioinit.c](WRK-v1.2/base/ntos/io/iomgr/ioinit.c#L681-L703) montre `IoInitSystem` appelant `IopInitializeBootDrivers` avec le bloc. Une image chargée ne signifie pas que son `DRIVER_OBJECT` est construit ou que son initialisation est terminée ; ces actions appartiennent au noyau. Les détails d'implémentation PnP absents du WRK ne sont pas inférés.

### Registre SYSTEM et configuration matérielle

- `RegistryBase` et `RegistryLength` décrivent une image mémoire du registre. Dans [config/cmsysini.c — CmpInitializeSystemHive](WRK-v1.2/base/ntos/config/cmsysini.c#L1633-L1684), le Configuration Manager utilise `RegistryBase` pour initialiser la ruche SYSTEM à partir de la mémoire (`HINIT_MEMORY`), ou en crée une si le pointeur est nul. Les chemins de services des pilotes boot-start désignent des clés de cette configuration, et non des noms d'objets pilotes déjà accessibles.
- `ConfigurationRoot` pointe vers un `CONFIGURATION_COMPONENT_DATA` : les liens `Parent`, `Child` et `Sibling` forment un arbre ; `ComponentEntry` contient un `CONFIGURATION_COMPONENT` (classe, type, flags, version, clé, masque d'affinité, tailles et identifiant), tandis que `ConfigurationData` pointe sur les données spécifiques du composant. Voir [arc.h](WRK-v1.2/public/internal/base/inc/arc.h#L43-L158). Dans [config/cmconfig.c](WRK-v1.2/base/ntos/config/cmconfig.c#L79-L205), `CmpInitializeHardwareConfiguration` lit la racine et, si elle existe, appelle `CmpSetupConfigurationTree` pour construire la configuration matérielle du registre. Ce n'est pas un inventaire exhaustif du matériel détecté ultérieurement par PnP.

### Périphérique de démarrage, disque et chemins ARC

`ArcBootDeviceName` et `NtBootPathName` servent à retrouver l'installation de Windows ; `ArcHalDeviceName` et `NtHalPathName` décrivent le chemin du côté chargeur/HAL. Les noms et les chemins ARC/NT sont distincts des lettres de lecteur, qui ne sont pas encore nécessairement attribuées.

- `ARC_DISK_INFORMATION` contient la tête `DiskSignatures`.
- Chaque `ARC_DISK_SIGNATURE` contient son maillon `ListEntry`, le nom `ArcName`, la signature `Signature` et `CheckSum`, ainsi que `ValidPartitionTable`, `xInt13`, `IsGpt` et `GptSignature` (16 octets). La définition possède aussi un octet `Reserved`.

Voir [arc.h](WRK-v1.2/public/internal/base/inc/arc.h#L234-L248). Le code [IopCreateArcNamesDisk](WRK-v1.2/base/ntos/io/iomgr/ioinit.c#L1344-L1374) compare notamment les signatures des disques et les sommes de contrôle ; [IopCreateArcNames](WRK-v1.2/base/ntos/io/iomgr/ioinit.c#L1961-L2000) exploite ces données pour établir les noms ARC et mémoriser le nom du disque de démarrage. Le but est de faire correspondre l'identification du chargeur aux objets de périphérique réellement reconnus par les pilotes de stockage.

### Tables NLS, options et extensions

`NLS_DATA_BLOCK` comporte trois pointeurs : `AnsiCodePageData`, `OemCodePageData` et `UnicodeCaseTableData` ([arc.h](WRK-v1.2/public/internal/base/inc/arc.h#L228-L232)). [ExpInitializeExecutive](WRK-v1.2/base/ntos/init/initos.c#L414-L431) les utilise pour initialiser les conversions avant d'établir les services plus riches du système. Plus tard, il calcule la taille des données `LoaderNlsData`, copie ces tables vers une allocation du noyau et réinitialise les traductions ([initos.c](WRK-v1.2/base/ntos/init/initos.c#L718-L761)).

`LoadOptions` transporte les options du chargeur sous forme de chaîne. Les différentes routines interprètent les options qui les concernent (par exemple `USERVA` dans [mm/mminit.c](WRK-v1.2/base/ntos/mm/mminit.c#L805-L823), pour les configurations concernées). Il ne s'agit pas encore des paramètres utilisateur d'un processus.

L'extension est définie dans [arc.h — LOADER_PARAMETER_EXTENSION](WRK-v1.2/public/internal/base/inc/arc.h#L266-L324). Elle complète le contrat et possède un champ de taille. Le code de réception teste la validité du chargeur avant de poursuivre ; certaines opérations vérifient également la taille de l'extension et la présence du pointeur avant de lire des données supplémentaires.

| Champ(s) de l'extension | Fonction |
|---|---|
| `Size`, `MajorVersion`, `MinorVersion` | Informations sur la taille et la version du bloc d'extension. |
| `Profile` | `PROFILE_PARAMETER_BLOCK` inclus directement : état de station d'accueil, capacités, identifiants ; voir [profiles.h](WRK-v1.2/public/internal/base/inc/profiles.h#L60-L69). |
| `InfFileImage`, `InfFileSize`, `DrvDBImage`, `DrvDBSize` | Données d'identification de machines ou pilotes problématiques. |
| `TriageDumpBlock` | Pointeur vers un bloc de triage lorsqu'il est présent. |
| `LoaderPagesSpanned` | Étendue de mémoire virtuelle du chargeur dont Mm ne peut pas récupérer les adresses virtuelles. |
| `HeadlessLoaderBlock` | Paramètres de console sans écran : port série, débit, paramètres PCI, type de terminal. Définition : [hdlsblk.h](WRK-v1.2/public/internal/base/inc/hdlsblk.h#L27-L67). |
| `SMBiosEPSHeader` | Pointeur vers l'en-tête du point d'entrée SMBIOS. |
| `NetworkLoaderBlock` | `NETWORK_LOADER_BLOCK` : pointeur et longueur du DHCP ACK et de la réponse BINL reçus lors d'un démarrage PXE ([arc.h](WRK-v1.2/public/internal/base/inc/arc.h#L330-L342)). |
| `HalpIRQLToTPR`, `HalpVectorToIRQL` | Tables de traduction IRQL exposées par la HAL, déclarées sous `_X86_` uniquement. |
| `FirmwareDescriptorListHead` | Tête de liste des descripteurs de localisation du firmware. |
| `AcpiTable`, `AcpiTableSize` | Copie mémoire de tables ACPI de remplacement et taille en octets, et non l'ensemble obligatoire des tables ACPI du firmware. |

Exemple de contrôle de taille : [config/cmsysini.c](WRK-v1.2/base/ntos/config/cmsysini.c#L664-L673) vérifie que l'extension atteint le champ `NetworkLoaderBlock` et que ce pointeur n'est pas nul avant de copier les paramètres de réseau dans le registre. Le bloc `SetupLoaderBlock` est distinct de cette extension ; [setupblk.h](WRK-v1.2/public/internal/base/inc/setupblk.h#L401-L640) décrit notamment le périphérique d'installation, les périphériques détectés, les fichiers de configuration et les flags d'installation. [initos.c](WRK-v1.2/base/ntos/init/initos.c#L312-L336) teste sa présence et ses flags text-mode/remote boot.

### Durée de vie : du bloc temporaire aux structures résidentes

| Moment | Traitement observable dans le WRK |
|---|---|
| Entrée et initialisation du CPU | `KiSystemStartup` et `KiInitializeBootStructures` utilisent les adresses nécessaires à l'environnement processeur. |
| Phase 0 | `ExpInitializeExecutive` passe le bloc à la HAL et à Mm ; initialise entre autres les tables NLS, la mémoire physique et les métadonnées des modules. |
| Phase 1 | Le bloc est encore passé aux gestionnaires, notamment à `CmInitSystem1`, `IoInitSystem` et à `PsInitSystem` ; les données indispensables sont consommées ou transférées dans les structures du noyau. |
| Fin de l'utilisation du bloc | Dans `Phase1InitializationDiscard`, `KeLoaderBlock` est remis à NULL s'il désigne le bloc concerné, puis `MmFreeLoaderBlock` est appelé. |

Les sources [initos.c](WRK-v1.2/base/ntos/init/initos.c#L1604-L1624) et [mminit.c — MmFreeLoaderBlock](WRK-v1.2/base/ntos/mm/mminit.c#L2886-L2944) établissent cette transition. Mm parcourt les descripteurs et récupère les plages appropriées, par exemple celles de `LoaderOsloaderHeap` et `LoaderNlsData` ; la récupération de `LoaderRegistryData` dépend notamment de `MmKeepBootRegistry` ([mminit.c](WRK-v1.2/base/ntos/mm/mminit.c#L3118-L3156)). Il ne libère donc pas indistinctement toutes les plages de la carte mémoire.

**Invariants et pièges.** Les trois listes sont des listes intrusives : un `Flink` désigne le maillon `LIST_ENTRY` de l'entrée suivante, pas nécessairement le début de l'objet contenant ce maillon. Le WRK emploie `CONTAINING_RECORD` avec le type et le nom du champ exacts. La taille des pointeurs et l'alignement changent entre x86 et amd64 ; ne pas supposer des offsets fixes à partir de la seule liste des champs. Ne pas conserver un pointeur issu de l'espace de travail du loader après sa récupération : la donnée doit avoir été transférée ou préservée explicitement.

**Exercice de lecture.** Partir de la définition dans `arc.h`, suivre `MemoryDescriptorListHead` jusqu'à `MiInitMachineDependent`, puis comparer `LoaderFree` et `LoaderFirmwarePermanent`. Suivre ensuite `LoadOrderListHead` jusqu'à `MiInitializeLoadedModuleList` et identifier ce qui devient résident. Pour retrouver les consommateurs des autres champs, depuis la racine du dépôt :

```bash
rg -n 'MemoryDescriptorListHead|LoadOrderListHead|BootDriverListHead' WRK-v1.2
rg -n 'RegistryBase|ConfigurationRoot|ArcDiskInformation|NlsData' WRK-v1.2
rg -n 'KeLoaderBlock|MmFreeLoaderBlock|NetworkLoaderBlock' WRK-v1.2
```

L'objectif est de distinguer les données déjà disponibles à l'entrée, les données que le noyau complète pendant le boot et celles qui doivent être conservées indépendamment du loader.

---

<a id="03-memory"></a>

## Memory Manager (Mm) : mémoire virtuelle, pages et défauts

**Problème technique.** Comment fournir un espace virtuel isolé et plus flexible que la RAM, sans allouer immédiatement une page physique à chaque adresse ?

**Théorie.** Réserver un intervalle virtuel, le committer et matérialiser une page sont des opérations distinctes. Les VAD décrivent les plages virtuelles ; les PTE/PDE décrivent la traduction matérielle et des états logiciels. La base PFN suit les pages physiques ; le working set représente les pages résidentes d'un processus. Un page fault peut être normal (demand zero, transition, copy-on-write, page à lire) ou une violation. Le processeur produit l'exception ; Mm résout ou retourne une erreur. La pagination du code/données dépend de l'IRQL et du contexte.

**Structures à inspecter :** `MMVAD, MMPTE, MMPFN, MMWSL, CONTROL_AREA, SECTION`.

**Sources :** [mm/allocvm.c](WRK-v1.2/base/ntos/mm/allocvm.c) · [mm/mmfault.c](WRK-v1.2/base/ntos/mm/mmfault.c) · [mm/pagfault.c](WRK-v1.2/base/ntos/mm/pagfault.c) · [ke/amd64/trap.asm](WRK-v1.2/base/ntos/ke/amd64/trap.asm) · [inc/mm.h](WRK-v1.2/base/ntos/inc/mm.h).

### Arborescence haut niveau → bas niveau (sélection)

```text
NtAllocateVirtualMemory
├── MiMakeProtectionMask
├── MiFindEmptyAddressRange
├── MiCheckForConflictingVadExistence
├── MiInsertVadCharges
├── MiInsertVad
├── MiChargeCommitment
└── MiGetPteAddress
KiPageFault
└── MmAccessFault [ASM]
    ├── MiCheckVirtualAddress
    ├── MiCopyOnWrite
    ├── MiDispatchFault
    │   ├── MiResolveDemandZeroFault
    │   │   ├── MiEnsureAvailablePageOrWait
    │   │   ├── MiRemoveZeroPageIfAny
    │   │   ├── MiRemoveAnyPage
    │   │   ├── MiInitializePfn
    │   │   ├── MiAddValidPageToWorkingSet
    │   │   └── KeZeroSinglePage
    │   ├── MiResolveTransitionFault
    │   ├── MiResolveProtoPteFault
    │   ├── MiResolvePageFileFault
    │   ├── IoPageRead
    │   ├── MiWaitForInPageComplete
    │   └── KeSetEvent
    └── MiResolveDemandZeroFault (voir ailleurs)
```

### Graphe Graphviz — 03-memory

```dot
digraph nt_03_memory {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "NtAllocateVirtualMemory" [fillcolor="#DBEAFE", penwidth=2];
  "KiPageFault" [fillcolor="#DBEAFE", penwidth=2];
  "NtAllocateVirtualMemory" -> "MiMakeProtectionMask";
  "NtAllocateVirtualMemory" -> "MiFindEmptyAddressRange";
  "NtAllocateVirtualMemory" -> "MiCheckForConflictingVadExistence";
  "NtAllocateVirtualMemory" -> "MiInsertVadCharges";
  "NtAllocateVirtualMemory" -> "MiInsertVad";
  "NtAllocateVirtualMemory" -> "MiChargeCommitment";
  "NtAllocateVirtualMemory" -> "MiGetPteAddress";
  "KiPageFault" -> "MmAccessFault" [color="#7C3AED", label="ASM"];
  "MmAccessFault" -> "MiCheckVirtualAddress";
  "MmAccessFault" -> "MiCopyOnWrite";
  "MmAccessFault" -> "MiDispatchFault";
  "MmAccessFault" -> "MiResolveDemandZeroFault";
  "MiDispatchFault" -> "MiResolveDemandZeroFault";
  "MiDispatchFault" -> "MiResolveTransitionFault";
  "MiDispatchFault" -> "MiResolveProtoPteFault";
  "MiDispatchFault" -> "MiResolvePageFileFault";
  "MiDispatchFault" -> "IoPageRead";
  "MiDispatchFault" -> "MiWaitForInPageComplete";
  "MiDispatchFault" -> "KeSetEvent";
  "MiResolveDemandZeroFault" -> "MiEnsureAvailablePageOrWait";
  "MiResolveDemandZeroFault" -> "MiRemoveZeroPageIfAny";
  "MiResolveDemandZeroFault" -> "MiRemoveAnyPage";
  "MiResolveDemandZeroFault" -> "MiInitializePfn";
  "MiResolveDemandZeroFault" -> "MiAddValidPageToWorkingSet";
  "MiResolveDemandZeroFault" -> "KeZeroSinglePage";
}
```

**Gestion des événements.** Un accès à une page absente déclenche KiPageFault ; un chemin de lecture peut attendre la fin d'une I/O. Dans MiDispatchFault, IoPageRead, KeSetEvent et MiWaitForInPageComplete apparaissent sur des branches spécifiques ; ne pas lire ces trois appels comme une séquence universelle.

**Invariants et pièges.** Respect des protections, cohérence PTE/PFN/TLB, synchronisation des structures de working set et PFN, accès paginable seulement au contexte permis.

**Exercice de lecture.** Comparer un accès demand-zero avec une page en transition et un défaut nécessitant une I/O ; trouver les modifications de PTE et les sorties d'erreur.

---

<a id="04-scheduler"></a>

## Scheduler (Ke) : du thread bloqué au processeur

**Problème technique.** Comment partager les CPU, garantir la réactivité et réveiller un thread sans corruption des files entre processeurs ?

**Théorie.** Le scheduler ordonnance les threads, pas directement les processus. KTHREAD porte l'état, la priorité et les données de wait ; KPRCB porte des données d'ordonnancement par CPU. Les priorités NT vont de 0 à 31, avec des classes variables et temps réel. L'affinité, le quantum, les priorités et les CPU disponibles influencent la sélection. Waiting → Ready ne veut pas dire Running immédiatement. Le deferred-ready réduit certains conflits de verrouillage.

**Structures à inspecter :** `KTHREAD, KPROCESS, KPRCB, KWAIT_BLOCK, DISPATCHER_HEADER`.

**Sources :** [ke/wait.c](WRK-v1.2/base/ntos/ke/wait.c) · [ke/waitsup.c](WRK-v1.2/base/ntos/ke/waitsup.c) · [ke/thredsup.c](WRK-v1.2/base/ntos/ke/thredsup.c) · [ke/thredobj.c](WRK-v1.2/base/ntos/ke/thredobj.c) · [ke/amd64/ctxswap.asm](WRK-v1.2/base/ntos/ke/amd64/ctxswap.asm) · [ke/amd64/clockint.asm](WRK-v1.2/base/ntos/ke/amd64/clockint.asm) · [ke/ki.h](WRK-v1.2/base/ntos/ke/ki.h).

### Arborescence haut niveau → bas niveau (sélection)

```text
KeWaitForSingleObject
├── KiWaitSatisfyOther
├── KiInsertOrSignalTimer
└── KiSwapThread
    ├── KiSelectReadyThread
    ├── KiProcessDeferredReadyList
    │   └── KiDeferredReadyThread
    │       ├── KiComputeNewPriority
    │       └── KiRequestDispatchInterrupt
    └── KiSwapContext [ASM : changement de contexte]
KiUnwaitThread
├── KiUnlinkThread
└── KiReadyThread
    └── KiInsertDeferredReadyList
        └── KiProcessDeferredReadyList [asynchrone : traitement différé] (voir ailleurs)
KiExitDispatcher
├── KiProcessDeferredReadyList (voir ailleurs)
├── KiSwapContext [ASM] (voir ailleurs)
└── KiDeliverApc
```

### Graphe Graphviz — 04-scheduler

```dot
digraph nt_04_scheduler {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "KeWaitForSingleObject" [fillcolor="#DBEAFE", penwidth=2];
  "KiUnwaitThread" [fillcolor="#DBEAFE", penwidth=2];
  "KiExitDispatcher" [fillcolor="#DBEAFE", penwidth=2];
  "KeWaitForSingleObject" -> "KiWaitSatisfyOther";
  "KeWaitForSingleObject" -> "KiInsertOrSignalTimer";
  "KeWaitForSingleObject" -> "KiSwapThread";
  "KiSwapThread" -> "KiSelectReadyThread";
  "KiSwapThread" -> "KiProcessDeferredReadyList";
  "KiSwapThread" -> "KiSwapContext" [color="#7C3AED", label="ASM : changement de contexte"];
  "KiUnwaitThread" -> "KiUnlinkThread";
  "KiUnwaitThread" -> "KiReadyThread";
  "KiReadyThread" -> "KiInsertDeferredReadyList";
  "KiInsertDeferredReadyList" -> "KiProcessDeferredReadyList" [style=dashed, color="#B45309", label="asynchrone : traitement différé"];
  "KiProcessDeferredReadyList" -> "KiDeferredReadyThread";
  "KiDeferredReadyThread" -> "KiComputeNewPriority";
  "KiDeferredReadyThread" -> "KiRequestDispatchInterrupt";
  "KiExitDispatcher" -> "KiProcessDeferredReadyList";
  "KiExitDispatcher" -> "KiSwapContext" [color="#7C3AED", label="ASM"];
  "KiExitDispatcher" -> "KiDeliverApc";
}
```

**Gestion des événements.** Le signal retire un thread de son attente (KiUnwaitThread), rend le thread éligible (KiReadyThread) puis le scheduler choisit éventuellement de le faire tourner. Un timeout, un APC et la satisfaction d'un objet peuvent mener à des résultats de wait différents.

**Invariants et pièges.** État du thread et listes cohérents sous les protections du dispatcher ; éviter de bloquer à DISPATCH_LEVEL ; un réveil ne garantit pas une exécution immédiate.

**Exercice de lecture.** Tracer les écritures de Thread->State, les listes deferred-ready et les décisions dans KiDeferredReadyThread. Comparer CPU local et CPU distant.

---

<a id="05-syscall"></a>

## Syscall : franchissement contrôlé de la frontière utilisateur/noyau

**Problème technique.** Comment autoriser un programme non privilégié à demander un service noyau sans lui permettre d'exécuter n'importe quelle adresse ?

**Théorie.** Sous amd64, un stub ntdll (hors WRK) place le numéro de service et exécute SYSCALL. KiSystemCall64 bascule le contexte d'entrée, établit le trap frame, consulte la table de services et vérifie la limite avant un appel indirect. Les routines Nt* vérifient les arguments et les droits selon PreviousMode ; les routines Zw* appelées par le noyau peuvent avoir une sémantique de mode différente. x86 utilise d'autres entrées (SYSENTER ou INT 2Eh selon la configuration). Ne pas supposer un numéro de service identique entre versions.

**Structures à inspecter :** `KTRAP_FRAME, KTHREAD, KSERVICE_TABLE_DESCRIPTOR, PreviousMode`.

**Sources :** [ke/amd64/trap.asm](WRK-v1.2/base/ntos/ke/amd64/trap.asm) · [ke/amd64/services.tab](WRK-v1.2/base/ntos/ke/amd64/services.tab) · [ke/amd64/systable.asm](WRK-v1.2/base/ntos/ke/amd64/systable.asm) · [ke/amd64/sysstubs.asm](WRK-v1.2/base/ntos/ke/amd64/sysstubs.asm) · [ex/event.c](WRK-v1.2/base/ntos/ex/event.c) · [ob/obwait.c](WRK-v1.2/base/ntos/ob/obwait.c).

### Arborescence haut niveau → bas niveau (sélection)

```text
ntdll!NtSetEvent (externe)
└── KiSystemCall64 [concept / à vérifier : instruction SYSCALL]
    ├── NtSetEvent [indirect : table de services, call r10]
    │   ├── KeGetPreviousMode
    │   ├── ObReferenceObjectByHandle
    │   ├── KeSetEvent
    │   └── ObDereferenceObject
    ├── NtWaitForSingleObject [indirect : autre numéro de service]
    │   ├── ObReferenceObjectByHandle (voir ailleurs)
    │   └── KeWaitForSingleObject
    └── KiConvertToGuiThread [ASM : branche spécifique]
```

### Graphe Graphviz — 05-syscall

```dot
digraph nt_05_syscall {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "ntdll!NtSetEvent (externe)" [fillcolor="#DBEAFE", penwidth=2];
  "KiSystemCall64" [fillcolor="#DBEAFE", penwidth=2];
  "ntdll!NtSetEvent (externe)" -> "KiSystemCall64" [style=dotted, color="#64748B", label="concept / à vérifier : instruction SYSCALL"];
  "KiSystemCall64" -> "NtSetEvent" [style=dashed, color="#2563EB", label="indirect : table de services, call r10"];
  "KiSystemCall64" -> "NtWaitForSingleObject" [style=dashed, color="#2563EB", label="indirect : autre numéro de service"];
  "KiSystemCall64" -> "KiConvertToGuiThread" [color="#7C3AED", label="ASM : branche spécifique"];
  "NtSetEvent" -> "KeGetPreviousMode";
  "NtSetEvent" -> "ObReferenceObjectByHandle";
  "NtSetEvent" -> "KeSetEvent";
  "NtSetEvent" -> "ObDereferenceObject";
  "NtWaitForSingleObject" -> "ObReferenceObjectByHandle";
  "NtWaitForSingleObject" -> "KeWaitForSingleObject";
}
```

**Gestion des événements.** NtSetEvent est une demande synchrone de signalement ; un thread réveillé peut être ordonnancé indépendamment. NtWaitForSingleObject peut suspendre le thread appelant avant le retour de syscall.

**Invariants et pièges.** Valider les adresses utilisateur, traiter exceptions et erreurs NTSTATUS, vérifier les droits, ne jamais confondre mode d'exécution courant et PreviousMode.

**Exercice de lecture.** Dans trap.asm, localiser swapgs, ThServiceTable, ThLimit, call r10 et KiSystemServiceExit ; suivre ensuite NtSetEvent en C.

---

<a id="06-security"></a>

## Security Reference Monitor (Se) : décisions d'accès

**Problème technique.** Comment décider si un sujet peut effectuer une action sur un objet en appliquant des droits cohérents ?

**Théorie.** Le token contient notamment SID, groupes, privilèges et restrictions. Un SECURITY_DESCRIPTOR contient propriétaire, DACL et éventuellement SACL. La DACL gouverne l'accès discrétionnaire ; la SACL sert notamment à l'audit. Une DACL absente/nulle n'a pas la même signification qu'une DACL vide. Les droits génériques sont mappés vers des droits spécifiques. Le contrôle à l'ouverture et le contrôle de l'accès déjà accordé à un handle sont distincts.

**Structures à inspecter :** `TOKEN, SID, ACL, ACE, SECURITY_DESCRIPTOR, SECURITY_SUBJECT_CONTEXT, ACCESS_MASK`.

**Sources :** [se/accessck.c](WRK-v1.2/base/ntos/se/accessck.c) · [ob/obref.c](WRK-v1.2/base/ntos/ob/obref.c) · [ob/obinsert.c](WRK-v1.2/base/ntos/ob/obinsert.c) · [ob/obse.c](WRK-v1.2/base/ntos/ob/obse.c) · [io/iomgr/loadunld.c](WRK-v1.2/base/ntos/io/iomgr/loadunld.c).

### Arborescence haut niveau → bas niveau (sélection)

```text
SeAccessCheck
├── SeLockSubjectContext
├── SepTokenIsOwner
├── SepAccessCheck
│   ├── SepSinglePrivilegeCheck
│   ├── SeTokenIsRestricted
│   ├── SepMaximumAccessCheck
│   └── SepNormalAccessCheck
└── SeUnlockSubjectContext
ObReferenceObjectByHandle
├── ExMapHandleToPointerEx
├── SeComputeDeniedAccesses
└── ObpAuditObjectAccess
NtLoadDriver
└── SeSinglePrivilegeCheck
```

### Graphe Graphviz — 06-security

```dot
digraph nt_06_security {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "SeAccessCheck" [fillcolor="#DBEAFE", penwidth=2];
  "ObReferenceObjectByHandle" [fillcolor="#DBEAFE", penwidth=2];
  "NtLoadDriver" [fillcolor="#DBEAFE", penwidth=2];
  "SeAccessCheck" -> "SeLockSubjectContext";
  "SeAccessCheck" -> "SepTokenIsOwner";
  "SeAccessCheck" -> "SepAccessCheck";
  "SeAccessCheck" -> "SeUnlockSubjectContext";
  "SepAccessCheck" -> "SepSinglePrivilegeCheck";
  "SepAccessCheck" -> "SeTokenIsRestricted";
  "SepAccessCheck" -> "SepMaximumAccessCheck";
  "SepAccessCheck" -> "SepNormalAccessCheck";
  "ObReferenceObjectByHandle" -> "ExMapHandleToPointerEx";
  "ObReferenceObjectByHandle" -> "SeComputeDeniedAccesses";
  "ObReferenceObjectByHandle" -> "ObpAuditObjectAccess";
  "NtLoadDriver" -> "SeSinglePrivilegeCheck";
}
```

**Gestion des événements.** La sécurité décide si le handle permet de signaler un événement ou d'attendre dessus. Elle ne modifie pas directement la liste d'attente. Les événements d'audit ne sont pas des KEVENT.

**Invariants et pièges.** Ne pas confondre authentification et autorisation ; préserver le mode d'accès, les privilèges requis et l'impersonation ; distinguer accès demandé, accordé et refusé.

**Exercice de lecture.** Comparer SepNormalAccessCheck et SepMaximumAccessCheck puis suivre le contrôle des droits d'un handle dans ObReferenceObjectByHandle.

---

<a id="07-driver-management"></a>

## Driver management (Io/Mm) : chargement et objets de pilotes

**Problème technique.** Comment charger un module privilégié, publier ses objets, initialiser ses points d'entrée et gérer sa durée de vie ?

**Théorie.** Un DRIVER_OBJECT décrit le pilote et ses callbacks ; un DEVICE_OBJECT représente une instance ou un endpoint de périphérique. Le registre Services fournit la configuration de chargement. Le Memory Manager mappe l'image PE ; l'I/O Manager prépare les objets et invoque le point d'entrée DriverEntry. Le chargeur peut passer par un worker système. PnP, gestion de l'alimentation et sources des pilotes matériels sont partiellement ou totalement absents du WRK.

**Structures à inspecter :** `DRIVER_OBJECT, DEVICE_OBJECT, DRIVER_EXTENSION, LOADER_PARAMETER_BLOCK, IRP`.

**Sources :** [io/iomgr/loadunld.c](WRK-v1.2/base/ntos/io/iomgr/loadunld.c) · [io/iomgr/internal.c](WRK-v1.2/base/ntos/io/iomgr/internal.c) · [io/iomgr/iosubs.c](WRK-v1.2/base/ntos/io/iomgr/iosubs.c) · [io/iomgr/ioinit.c](WRK-v1.2/base/ntos/io/iomgr/ioinit.c) · [ex/worker.c](WRK-v1.2/base/ntos/ex/worker.c).

### Arborescence haut niveau → bas niveau (sélection)

```text
NtLoadDriver
├── SeSinglePrivilegeCheck
├── KeInitializeEvent
├── IopLoadUnloadDriver
│   ├── IopOpenRegistryKey
│   ├── IopLoadDriver
│   │   ├── MmLoadSystemImage
│   │   ├── ObCreateObject
│   │   ├── ObInsertObject
│   │   ├── DriverObject->DriverInit [indirect : DriverEntry du module]
│   │   │   └── IoCreateDevice [concept / à vérifier : si le pilote en a besoin] (voir ailleurs)
│   │   └── MmFreeDriverInitialization
│   └── KeSetEvent
├── ExInitializeWorkItem
├── ExQueueWorkItem
│   └── IopLoadUnloadDriver [asynchrone : callback du worker] (voir ailleurs)
└── KeWaitForSingleObject
IoCreateDevice
├── IopCreateDefaultDeviceSecurityDescriptor
├── ObCreateObject (voir ailleurs)
├── KeInitializeEvent (voir ailleurs)
├── KeInitializeDeviceQueue
└── ObInsertObject (voir ailleurs)
```

### Graphe Graphviz — 07-driver-management

```dot
digraph nt_07_driver_management {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "NtLoadDriver" [fillcolor="#DBEAFE", penwidth=2];
  "IoCreateDevice" [fillcolor="#DBEAFE", penwidth=2];
  "NtLoadDriver" -> "SeSinglePrivilegeCheck";
  "NtLoadDriver" -> "KeInitializeEvent";
  "NtLoadDriver" -> "IopLoadUnloadDriver";
  "NtLoadDriver" -> "ExInitializeWorkItem";
  "NtLoadDriver" -> "ExQueueWorkItem";
  "ExQueueWorkItem" -> "IopLoadUnloadDriver" [style=dashed, color="#B45309", label="asynchrone : callback du worker"];
  "NtLoadDriver" -> "KeWaitForSingleObject";
  "IopLoadUnloadDriver" -> "IopOpenRegistryKey";
  "IopLoadUnloadDriver" -> "IopLoadDriver";
  "IopLoadUnloadDriver" -> "KeSetEvent";
  "IopLoadDriver" -> "MmLoadSystemImage";
  "IopLoadDriver" -> "ObCreateObject";
  "IopLoadDriver" -> "ObInsertObject";
  "IopLoadDriver" -> "DriverObject->DriverInit" [style=dashed, color="#2563EB", label="indirect : DriverEntry du module"];
  "IopLoadDriver" -> "MmFreeDriverInitialization";
  "DriverObject->DriverInit" -> "IoCreateDevice" [style=dotted, color="#64748B", label="concept / à vérifier : si le pilote en a besoin"];
  "IoCreateDevice" -> "IopCreateDefaultDeviceSecurityDescriptor";
  "IoCreateDevice" -> "ObCreateObject";
  "IoCreateDevice" -> "KeInitializeEvent";
  "IoCreateDevice" -> "KeInitializeDeviceQueue";
  "IoCreateDevice" -> "ObInsertObject";
}
```

**Gestion des événements.** Le demandeur peut bloquer sur loadPacket.Event. Le callback IopLoadUnloadDriver stocke le résultat et signale l'événement ; le thread d'origine peut reprendre. Le chemin direct et le chemin worker sont alternatifs.

**Invariants et pièges.** Vérifier le privilège de chargement, la réussite de DriverEntry et les durées de vie de l'image, du driver et de ses devices ; ne pas décharger un module dont des callbacks restent actifs.

**Exercice de lecture.** Lire NtLoadDriver puis IopLoadUnloadDriver et IopLoadDriver : localiser la branche worker, l'adresse du point d'entrée et l'initialisation de MajorFunction.

---

<a id="08-io"></a>

## I/O Manager : IRP, dispatch et complétion

**Problème technique.** Comment faire circuler une requête entre couches de pilotes, prendre en charge les opérations asynchrones et retourner le résultat au bon appelant ?

**Théorie.** Un IRP contient l'état de la requête (IoStatus), ses buffers ou MDL et des IO_STACK_LOCATION. Chaque niveau traite ou transmet la requête à la couche suivante. Le champ MajorFunction sélectionne le callback du driver. Fast I/O peut éviter un IRP sur certaines branches ; buffered, direct et neither I/O n'ont pas la même gestion de buffers. STATUS_PENDING ne signifie pas un échec. La complétion remonte la pile, invoque des callbacks et peut remettre le traitement final au contexte du thread demandeur via APC.

**Structures à inspecter :** `IRP, IO_STACK_LOCATION, FILE_OBJECT, DEVICE_OBJECT, IO_STATUS_BLOCK, MDL`.

**Sources :** [io/iomgr/read.c](WRK-v1.2/base/ntos/io/iomgr/read.c) · [io/iomgr/internal.c](WRK-v1.2/base/ntos/io/iomgr/internal.c) · [io/iomgr/iosubs.c](WRK-v1.2/base/ntos/io/iomgr/iosubs.c) · [ke/apcobj.c](WRK-v1.2/base/ntos/ke/apcobj.c) · [ke/apcsup.c](WRK-v1.2/base/ntos/ke/apcsup.c) · [ke/wait.c](WRK-v1.2/base/ntos/ke/wait.c).

### Arborescence haut niveau → bas niveau (sélection)

```text
NtReadFile
├── ObReferenceObjectByHandle
├── IoGetRelatedDeviceObject
├── KeClearEvent
├── IopAllocateIrp
├── IoGetNextIrpStackLocation
├── IoAllocateMdl
├── MmProbeAndLockPages
└── IopSynchronousServiceTail
    ├── IoCallDriver
    │   └── IofCallDriver
    │       ├── IopfCallDriver
    │       │   └── MajorFunction[IRP_MJ_READ] [indirect : dispatch ; corps C non localisé ici]
    │       │       └── IofCompleteRequest [concept / à vérifier : le pilote complète ou transmet]
    │       │           └── pIofCompleteRequest [indirect : pointeur de complétion]
    │       │               └── IopfCompleteRequest [indirect : implémentation normale]
    │       │                   ├── CompletionRoutine [indirect : remontée de pile]
    │       │                   ├── KeInitializeApc
    │       │                   ├── KeInsertQueueApc
    │       │                   │   └── KiInsertQueueApc
    │       │                   │       └── IopCompleteRequest [asynchrone : APC de complétion selon le chemin]
    │       │                   ├── KeSetEvent
    │       │                   └── IoFreeIrp
    │       └── pIofCallDriver [indirect : branche instrumentation]
    ├── KeWaitForSingleObject
    └── IopCompleteRequest (voir ailleurs)
```

### Graphe Graphviz — 08-io

```dot
digraph nt_08_io {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "NtReadFile" [fillcolor="#DBEAFE", penwidth=2];
  "IofCompleteRequest" [fillcolor="#DBEAFE", penwidth=2];
  "NtReadFile" -> "ObReferenceObjectByHandle";
  "NtReadFile" -> "IoGetRelatedDeviceObject";
  "NtReadFile" -> "KeClearEvent";
  "NtReadFile" -> "IopAllocateIrp";
  "NtReadFile" -> "IoGetNextIrpStackLocation";
  "NtReadFile" -> "IoAllocateMdl";
  "NtReadFile" -> "MmProbeAndLockPages";
  "NtReadFile" -> "IopSynchronousServiceTail";
  "IopSynchronousServiceTail" -> "IoCallDriver";
  "IoCallDriver" -> "IofCallDriver";
  "IofCallDriver" -> "IopfCallDriver";
  "IofCallDriver" -> "pIofCallDriver" [style=dashed, color="#2563EB", label="indirect : branche instrumentation"];
  "IopfCallDriver" -> "MajorFunction[IRP_MJ_READ]" [style=dashed, color="#2563EB", label="indirect : dispatch ; corps C non localisé ici"];
  "MajorFunction[IRP_MJ_READ]" -> "IofCompleteRequest" [style=dotted, color="#64748B", label="concept / à vérifier : le pilote complète ou transmet"];
  "IopSynchronousServiceTail" -> "KeWaitForSingleObject";
  "IopSynchronousServiceTail" -> "IopCompleteRequest";
  "IofCompleteRequest" -> "pIofCompleteRequest" [style=dashed, color="#2563EB", label="indirect : pointeur de complétion"];
  "pIofCompleteRequest" -> "IopfCompleteRequest" [style=dashed, color="#2563EB", label="indirect : implémentation normale"];
  "IopfCompleteRequest" -> "CompletionRoutine" [style=dashed, color="#2563EB", label="indirect : remontée de pile"];
  "IopfCompleteRequest" -> "KeInitializeApc";
  "IopfCompleteRequest" -> "KeInsertQueueApc";
  "KeInsertQueueApc" -> "KiInsertQueueApc";
  "KiInsertQueueApc" -> "IopCompleteRequest" [style=dashed, color="#B45309", label="asynchrone : APC de complétion selon le chemin"];
  "IopfCompleteRequest" -> "KeSetEvent";
  "IopfCompleteRequest" -> "IoFreeIrp";
}
```

**Gestion des événements.** Une I/O synchrone peut bloquer dans IopSynchronousServiceTail ; une I/O asynchrone peut retourner STATUS_PENDING. Un événement utilisateur, un FILE_OBJECT, un APC ou un port de complétion peuvent intervenir selon la configuration. Les chemins de complétion directe et par APC sont alternatifs ; tous les IRP ne passent pas par chaque nœud.

**Invariants et pièges.** Ne pas compléter deux fois un IRP ; garder les buffers valides ; respecter l'ownership, les callbacks, l'annulation et le contrat de pending ; une completion routine peut arrêter temporairement la remontée.

**Exercice de lecture.** Suivre une lecture qui ne prend pas Fast I/O. Repérer l'initialisation de l'IRP, le test STATUS_PENDING, les callbacks et les branches KeSetEvent/KeInsertQueueApc.

---

<a id="09-cache"></a>

## Cache Manager (Cc) : cache de fichiers et write-back

**Problème technique.** Comment éviter des accès disque répétés tout en gardant cohérentes les pages mises en cache et les fichiers ?

**Théorie.** Le Cache Manager travaille avec le Memory Manager sur des vues de fichiers. VACB associe une portion de fichier à une adresse virtuelle du cache ; SHARED_CACHE_MAP suit l'état partagé. Une lecture cachée peut déclencher un page fault ; la prélecture anticipe des accès. Les écritures modifient des pages qui peuvent être flushées plus tard par le lazy writer. Une écriture cachée n'implique pas que les données soient durables sur le disque ; les contrats du filesystem et du stockage comptent.

**Structures à inspecter :** `SHARED_CACHE_MAP, PRIVATE_CACHE_MAP, VACB, BCB, FILE_OBJECT, SECTION_OBJECT_POINTERS`.

**Sources :** [cache/copysup.c](WRK-v1.2/base/ntos/cache/copysup.c) · [cache/lazyrite.c](WRK-v1.2/base/ntos/cache/lazyrite.c) · [cache/vacbsup.c](WRK-v1.2/base/ntos/cache/vacbsup.c) · [cache/pinsup.c](WRK-v1.2/base/ntos/cache/pinsup.c) · [cache/fssup.c](WRK-v1.2/base/ntos/cache/fssup.c) · [mm/pagfault.c](WRK-v1.2/base/ntos/mm/pagfault.c).

### Arborescence haut niveau → bas niveau (sélection)

```text
CcCopyRead
├── MmCheckCachedPageState
├── CcScheduleReadAhead
├── CcGetVirtualAddress
├── CcPinFileData
├── RtlCopyBytes
│   └── KiPageFault [concept / à vérifier : si page non résidente]
│       └── MmAccessFault [ASM]
├── CcFreeVirtualAddress
└── CcUnpinFileData
CcCopyWrite
├── ExAcquireFastLock
├── RtlCopyBytes (voir ailleurs)
├── CcMapAndCopy
├── ExAcquireFastMutex
└── ExReleaseFastMutex
CcLazyWriteScan
└── KeSetTimer
    └── Expiration du timer [asynchrone]
        └── Travail lazy writer [concept / à vérifier : planification de fond]
```

### Graphe Graphviz — 09-cache

```dot
digraph nt_09_cache {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "CcCopyRead" [fillcolor="#DBEAFE", penwidth=2];
  "CcCopyWrite" [fillcolor="#DBEAFE", penwidth=2];
  "CcLazyWriteScan" [fillcolor="#DBEAFE", penwidth=2];
  "CcCopyRead" -> "MmCheckCachedPageState";
  "CcCopyRead" -> "CcScheduleReadAhead";
  "CcCopyRead" -> "CcGetVirtualAddress";
  "CcCopyRead" -> "CcPinFileData";
  "CcCopyRead" -> "RtlCopyBytes";
  "CcCopyRead" -> "CcFreeVirtualAddress";
  "CcCopyRead" -> "CcUnpinFileData";
  "CcCopyWrite" -> "ExAcquireFastLock";
  "CcCopyWrite" -> "RtlCopyBytes";
  "CcCopyWrite" -> "CcMapAndCopy";
  "CcCopyWrite" -> "ExAcquireFastMutex";
  "CcCopyWrite" -> "ExReleaseFastMutex";
  "CcLazyWriteScan" -> "KeSetTimer";
  "KeSetTimer" -> "Expiration du timer" [style=dashed, color="#B45309", label="asynchrone"];
  "Expiration du timer" -> "Travail lazy writer" [style=dotted, color="#64748B", label="concept / à vérifier : planification de fond"];
  "RtlCopyBytes" -> "KiPageFault" [style=dotted, color="#64748B", label="concept / à vérifier : si page non résidente"];
  "KiPageFault" -> "MmAccessFault" [color="#7C3AED", label="ASM"];
}
```

**Gestion des événements.** Le timer déclenche périodiquement du travail de fond. La lecture peut dépendre d'une I/O de pagination ; les callbacks filesystem et les événements de synchronisation empêchent certaines races entre flush et modification. Ne pas confondre cache fichier et caches CPU.

**Invariants et pièges.** Les vues doivent rester valides pendant leur utilisation ; gérer les dirty pages, les verrous et les échecs de flush ; le code appelant doit respecter la possibilité d'attendre.

**Exercice de lecture.** Comparer les chemins Wait=TRUE/FALSE de CcCopyRead et CcCopyWrite ; lire lazyrite.c pour identifier les files de travail et les callbacks.

---

<a id="10-mutex"></a>

## Mutex, mutant et synchronisation : exclure les accès concurrents

**Problème technique.** Comment rendre atomique une opération partagée et permettre l'attente sans gaspiller le CPU ni provoquer de deadlock ?

**Théorie.** Le mutex NT (KMUTANT) est un objet dispatcher avec propriétaire et récursion ; son état permet l'acquisition ou l'attente. Un mutant exposé par Nt* peut signaler un abandon de propriétaire. Un FAST_MUTEX, un guarded mutex, un push lock, un ERESOURCE et un spin lock ont des contrats distincts. Un spin lock ne doit pas servir à dormir ; l'IRQL et la désactivation d'APC varient selon le mécanisme. Un événement n'a pas de propriétaire et ne remplace pas un mutex.

**Structures à inspecter :** `KMUTANT, DISPATCHER_HEADER, KTHREAD, KWAIT_BLOCK, FAST_MUTEX, KSPIN_LOCK`.

**Sources :** [ex/mutant.c](WRK-v1.2/base/ntos/ex/mutant.c) · [ke/mutntobj.c](WRK-v1.2/base/ntos/ke/mutntobj.c) · [ke/wait.c](WRK-v1.2/base/ntos/ke/wait.c) · [ke/waitsup.c](WRK-v1.2/base/ntos/ke/waitsup.c) · [ex/fmutexc.c](WRK-v1.2/base/ntos/ex/fmutexc.c) · [ex/pushlock.c](WRK-v1.2/base/ntos/ex/pushlock.c) · [ex/resource.c](WRK-v1.2/base/ntos/ex/resource.c).

### Arborescence haut niveau → bas niveau (sélection)

```text
NtReleaseMutant
├── ObReferenceObjectByHandle
├── KeReleaseMutant
│   ├── KiLockDispatcherDatabase
│   ├── KeGetCurrentThread
│   ├── KiWaitTest
│   │   ├── KiWaitSatisfyAny
│   │   └── KiUnwaitThread
│   │       ├── KiUnlinkThread
│   │       └── KiReadyThread
│   └── KiUnlockDispatcherDatabase
└── ObDereferenceObject
KeWaitForSingleObject
├── KiWaitSatisfyMutant
└── KiSwapThread
```

### Graphe Graphviz — 10-mutex

```dot
digraph nt_10_mutex {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "NtReleaseMutant" [fillcolor="#DBEAFE", penwidth=2];
  "KeWaitForSingleObject" [fillcolor="#DBEAFE", penwidth=2];
  "NtReleaseMutant" -> "ObReferenceObjectByHandle";
  "NtReleaseMutant" -> "KeReleaseMutant";
  "NtReleaseMutant" -> "ObDereferenceObject";
  "KeReleaseMutant" -> "KiLockDispatcherDatabase";
  "KeReleaseMutant" -> "KeGetCurrentThread";
  "KeReleaseMutant" -> "KiWaitTest";
  "KeReleaseMutant" -> "KiUnlockDispatcherDatabase";
  "KiWaitTest" -> "KiWaitSatisfyAny";
  "KiWaitTest" -> "KiUnwaitThread";
  "KiUnwaitThread" -> "KiUnlinkThread";
  "KiUnwaitThread" -> "KiReadyThread";
  "KeWaitForSingleObject" -> "KiWaitSatisfyMutant";
  "KeWaitForSingleObject" -> "KiSwapThread";
}
```

**Gestion des événements.** Lors de la dernière libération d'un mutant, le dispatcher peut satisfaire une attente. L'état du verrou et le propriétaire changent selon la logique d'acquisition, pas simplement lorsque le thread devient Ready.

**Invariants et pièges.** Respecter le propriétaire et la récursion ; définir un ordre d'acquisition ; éviter les attentes à IRQL élevé ; séparer protection des données et notification de changement d'état.

**Exercice de lecture.** Lire les tests OwnerThread, SignalState et Abandoned dans mutntobj.c ; comparer avec KeSetEvent et les fast mutex.

---

<a id="11-interruptions"></a>

## Interruptions, ISR, DPC et APC

**Problème technique.** Comment traiter un événement matériel rapidement sans bloquer le processeur au niveau d'interruption ?

**Théorie.** Une interruption matérielle est asynchrone par rapport au thread courant ; une exception CPU est liée à une instruction ; une syscall est une entrée volontaire. L'IDT mène à un handler. KINTERRUPT porte le callback ISR ; la HAL abstrait une partie du contrôleur d'interruptions. L'ISR reconnaît la source et peut programmer un DPC. Le DPC s'exécute généralement à DISPATCH_LEVEL ; un APC s'exécute dans le contexte d'un thread et obéit à des conditions de délivrance. Les IRQL ne sont ni les priorités de thread ni des niveaux de privilège CPU.

**Structures à inspecter :** `KINTERRUPT, KDPC, KAPC, KPRCB, KTRAP_FRAME, IDT`.

**Sources :** [ke/amd64/intobj.c](WRK-v1.2/base/ntos/ke/amd64/intobj.c) · [ke/amd64/intsup.asm](WRK-v1.2/base/ntos/ke/amd64/intsup.asm) · [ke/amd64/dpcint.asm](WRK-v1.2/base/ntos/ke/amd64/dpcint.asm) · [ke/dpcobj.c](WRK-v1.2/base/ntos/ke/dpcobj.c) · [ke/dpcsup.c](WRK-v1.2/base/ntos/ke/dpcsup.c) · [ke/apcobj.c](WRK-v1.2/base/ntos/ke/apcobj.c) · [ke/apcsup.c](WRK-v1.2/base/ntos/ke/apcsup.c).

### Arborescence haut niveau → bas niveau (sélection)

```text
KeConnectInterrupt
├── HalVectorToIDTEntry
├── KeSetIdtHandlerAddress
└── HalEnableSystemInterrupt
IRQ matériel
└── KiInterruptDispatch [concept / à vérifier : IDT ; variante possible]
    └── ISR du pilote [indirect : InServiceRoutine]
        └── KeInsertQueueDpc [concept / à vérifier : si nécessaire]
            ├── KeRaiseIrql
            ├── KiSelectDpcData
            ├── KiAcquireSpinLock
            ├── KiRequestSoftwareInterrupt
            │   └── KiRetireDpcList [asynchrone : via interruption/dispatch DPC]
            │       ├── KiTimerExpiration
            │       ├── Routine DPC [indirect : callback différé]
            │       │   ├── KeSetEvent [concept / à vérifier : si travail terminé]
            │       │   └── IofCompleteRequest [concept / à vérifier : si IRP terminé]
            │       └── KiProcessDeferredReadyList
            └── KiSendSoftwareInterrupt
```

### Graphe Graphviz — 11-interruptions

```dot
digraph nt_11_interruptions {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "KeConnectInterrupt" [fillcolor="#DBEAFE", penwidth=2];
  "IRQ matériel" [fillcolor="#DBEAFE", penwidth=2];
  "KeInsertQueueDpc" [fillcolor="#DBEAFE", penwidth=2];
  "KeConnectInterrupt" -> "HalVectorToIDTEntry";
  "KeConnectInterrupt" -> "KeSetIdtHandlerAddress";
  "KeConnectInterrupt" -> "HalEnableSystemInterrupt";
  "IRQ matériel" -> "KiInterruptDispatch" [style=dotted, color="#64748B", label="concept / à vérifier : IDT ; variante possible"];
  "KiInterruptDispatch" -> "ISR du pilote" [style=dashed, color="#2563EB", label="indirect : InServiceRoutine"];
  "ISR du pilote" -> "KeInsertQueueDpc" [style=dotted, color="#64748B", label="concept / à vérifier : si nécessaire"];
  "KeInsertQueueDpc" -> "KeRaiseIrql";
  "KeInsertQueueDpc" -> "KiSelectDpcData";
  "KeInsertQueueDpc" -> "KiAcquireSpinLock";
  "KeInsertQueueDpc" -> "KiRequestSoftwareInterrupt";
  "KeInsertQueueDpc" -> "KiSendSoftwareInterrupt";
  "KiRequestSoftwareInterrupt" -> "KiRetireDpcList" [style=dashed, color="#B45309", label="asynchrone : via interruption/dispatch DPC"];
  "KiRetireDpcList" -> "KiTimerExpiration";
  "KiRetireDpcList" -> "Routine DPC" [style=dashed, color="#2563EB", label="indirect : callback différé"];
  "KiRetireDpcList" -> "KiProcessDeferredReadyList";
  "Routine DPC" -> "KeSetEvent" [style=dotted, color="#64748B", label="concept / à vérifier : si travail terminé"];
  "Routine DPC" -> "IofCompleteRequest" [style=dotted, color="#64748B", label="concept / à vérifier : si IRP terminé"];
}
```

**Gestion des événements.** Une IRQ ne signale pas automatiquement un KEVENT. Le pilote choisit le traitement ; il peut différer le travail par DPC, terminer un IRP ou notifier un événement. Un DPC ordinaire ne doit pas attendre un objet avec timeout non nul. Reporter le travail bloquant vers un worker à PASSIVE_LEVEL.

**Invariants et pièges.** ISR courte, données accessibles à l'IRQL courant, protection des données partagées, pas de wait bloquant à DIRQL/DISPATCH_LEVEL, ne pas confondre ISR et DPC.

**Exercice de lecture.** Dans intsup.asm, repérer l'appel indirect InServiceRoutine. Dans dpcobj.c et dpcsup.c, repérer mise en file, choix du CPU, traitement et callback.

---

<a id="12-driver-models"></a>

## Driver models : legacy NT, WDM, filtres, KMDF et UMDF

**Problème technique.** Comment normaliser l'interface entre périphériques et OS tout en séparant les responsabilités et le cycle de vie des couches ?

**Théorie.** Un driver legacy NT enregistre ses points d'entrée et crée éventuellement des devices sans participer au modèle PnP WDM complet. WDM structure une pile PDO (bus), FDO (fonction) et Filter DO ; les requêtes descendent et les complétions remontent. WDF (KMDF noyau, UMDF utilisateur) ajoute une abstraction à callbacks, files, objets et gestion de durée de vie. Le WRK v1.2 permet d'étudier le socle NT/WDM, pas l'implémentation des frameworks WDF ni la totalité PnP/Power. Les miniports et minifiltres dépendent de frameworks spécialisés non fournis.

**Structures à inspecter :** `DRIVER_OBJECT, DEVICE_OBJECT, IRP, IO_STACK_LOCATION ; WDFDEVICE et WDFQUEUE (externes)`.

**Sources :** [io/iomgr/iosubs.c](WRK-v1.2/base/ntos/io/iomgr/iosubs.c) · [io/iomgr/internal.c](WRK-v1.2/base/ntos/io/iomgr/internal.c) · [io/iomgr/read.c](WRK-v1.2/base/ntos/io/iomgr/read.c) · [io/iomgr/ioinit.c](WRK-v1.2/base/ntos/io/iomgr/ioinit.c).

### Arborescence haut niveau → bas niveau (sélection)

```text
DriverEntry (externe)
├── IoCreateDevice [concept / à vérifier : legacy / FDO / filtre selon cas]
├── MajorFunction[IRP_MJ_*] [concept / à vérifier : enregistrement de callbacks]
└── AddDevice [concept / à vérifier : enregistrement WDM, pas appel direct]
    ├── IoCreateDevice [concept / à vérifier : callback PnP] (voir ailleurs)
    └── IoAttachDeviceToDeviceStack [concept / à vérifier : pile WDM]
IofCallDriver
└── IopfCallDriver
    └── Dispatch du pilote supérieur [indirect : sélection MajorFunction]
        └── Dispatch du pilote inférieur [concept / à vérifier : transfert via IoCallDriver]
            └── IofCompleteRequest [concept / à vérifier : complétion]
                └── pIofCompleteRequest [indirect]
                    └── IopfCompleteRequest [indirect]
                        └── CompletionRoutine [indirect : remontée]
KMDF / UMDF (externes)
└── EvtIoRead (exemple) [concept / à vérifier : callback framework]
```

### Graphe Graphviz — 12-driver-models

```dot
digraph nt_12_driver_models {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "DriverEntry (externe)" [fillcolor="#DBEAFE", penwidth=2];
  "IofCallDriver" [fillcolor="#DBEAFE", penwidth=2];
  "DriverEntry (externe)" -> "IoCreateDevice" [style=dotted, color="#64748B", label="concept / à vérifier : legacy / FDO / filtre selon cas"];
  "DriverEntry (externe)" -> "MajorFunction[IRP_MJ_*]" [style=dotted, color="#64748B", label="concept / à vérifier : enregistrement de callbacks"];
  "DriverEntry (externe)" -> "AddDevice" [style=dotted, color="#64748B", label="concept / à vérifier : enregistrement WDM, pas appel direct"];
  "AddDevice" -> "IoCreateDevice" [style=dotted, color="#64748B", label="concept / à vérifier : callback PnP"];
  "AddDevice" -> "IoAttachDeviceToDeviceStack" [style=dotted, color="#64748B", label="concept / à vérifier : pile WDM"];
  "IofCallDriver" -> "IopfCallDriver";
  "IopfCallDriver" -> "Dispatch du pilote supérieur" [style=dashed, color="#2563EB", label="indirect : sélection MajorFunction"];
  "Dispatch du pilote supérieur" -> "Dispatch du pilote inférieur" [style=dotted, color="#64748B", label="concept / à vérifier : transfert via IoCallDriver"];
  "Dispatch du pilote inférieur" -> "IofCompleteRequest" [style=dotted, color="#64748B", label="concept / à vérifier : complétion"];
  "IofCompleteRequest" -> "pIofCompleteRequest" [style=dashed, color="#2563EB", label="indirect"];
  "pIofCompleteRequest" -> "IopfCompleteRequest" [style=dashed, color="#2563EB", label="indirect"];
  "IopfCompleteRequest" -> "CompletionRoutine" [style=dashed, color="#2563EB", label="indirect : remontée"];
  "KMDF / UMDF (externes)" -> "EvtIoRead (exemple)" [style=dotted, color="#64748B", label="concept / à vérifier : callback framework"];
}
```

**Gestion des événements.** Un driver WDM peut recevoir des IRP de lecture, PnP ou Power, qui ne sont pas des KEVENT. Il peut aussi utiliser des ISR, DPC, événements, queues et routines de complétion. KMDF/UMDF ajoutent leurs propres callbacks et contrats ; EvtIoRead ne se trouve pas dans le code WRK.

**Invariants et pièges.** Respecter le modèle du driver, l'ordre PnP/Power, la pile, la durée de vie des devices, les callbacks et l'IRQL. Les nœuds externes ne sont pas une preuve d'implémentation dans ce dépôt.

**Exercice de lecture.** Dans internal.c, localiser l'affectation de DriverInit et MajorFunction. Comparer avec le modèle WDM décrit par Microsoft Learn.

---

<a id="13-events"></a>

## Événements : signalement, wait, timeout et reprise

**Problème technique.** Comment notifier un thread sans perdre la synchronisation entre le test d'état et l'inscription en attente ?

**Théorie.** KEVENT est un objet dispatcher avec SignalState et WaitListHead. NotificationEvent (manual-reset) reste signalé jusqu'au reset et peut libérer plusieurs attentes ; SynchronizationEvent (auto-reset) satisfait une attente éligible et consomme le signal. Si personne n'attend, un signal peut rester disponible. Un événement binaire ne compte pas les occurrences : plusieurs SetEvent peuvent se fusionner. KeWaitForSingleObject vérifie l'état, sinon prépare KWAIT_BLOCK et un éventuel timer, puis cède le CPU. Les listes et l'état sont synchronisés sous les protections du dispatcher. KeSetEvent peut réveiller sans changer immédiatement de contexte ; son argument Wait implique un contrat spécifique si TRUE.

**Structures à inspecter :** `KEVENT, DISPATCHER_HEADER, KWAIT_BLOCK, KTHREAD, KTIMER, KPRCB`.

**Sources :** [ex/event.c](WRK-v1.2/base/ntos/ex/event.c) · [ob/obwait.c](WRK-v1.2/base/ntos/ob/obwait.c) · [ke/eventobj.c](WRK-v1.2/base/ntos/ke/eventobj.c) · [ke/wait.c](WRK-v1.2/base/ntos/ke/wait.c) · [ke/ki.h](WRK-v1.2/base/ntos/ke/ki.h) · [ke/waitsup.c](WRK-v1.2/base/ntos/ke/waitsup.c) · [ke/thredsup.c](WRK-v1.2/base/ntos/ke/thredsup.c) · [ke/timersup.c](WRK-v1.2/base/ntos/ke/timersup.c).

### Arborescence haut niveau → bas niveau (sélection)

```text
NtCreateEvent
├── ObCreateObject
├── KeInitializeEvent
└── ObInsertObject
NtWaitForSingleObject
├── ObReferenceObjectByHandle
└── KeWaitForSingleObject
    ├── KiWaitSatisfyOther
    ├── KiInsertOrSignalTimer
    └── KiSwapThread
NtSetEvent
├── ObReferenceObjectByHandle (voir ailleurs)
├── KeSetEvent
│   ├── KiLockDispatcherDatabase
│   ├── KiWaitTestWithoutSideEffects
│   │   └── KiUnwaitThread
│   │       ├── KiUnlinkThread
│   │       └── KiReadyThread
│   │           └── KiInsertDeferredReadyList
│   │               └── KiProcessDeferredReadyList [asynchrone : traitement ultérieur]
│   │                   └── KiDeferredReadyThread
│   │                       └── KiRequestDispatchInterrupt
│   ├── KiWaitTestSynchronizationObject
│   │   └── KiUnwaitThread (voir ailleurs)
│   └── KiUnlockDispatcherDatabase
└── ObDereferenceObject
KiExitDispatcher
├── KiProcessDeferredReadyList (voir ailleurs)
└── KiSwapContext [ASM : si changement de contexte]
```

### Graphe Graphviz — 13-events

```dot
digraph nt_13_events {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "NtCreateEvent" [fillcolor="#DBEAFE", penwidth=2];
  "NtWaitForSingleObject" [fillcolor="#DBEAFE", penwidth=2];
  "NtSetEvent" [fillcolor="#DBEAFE", penwidth=2];
  "KiExitDispatcher" [fillcolor="#DBEAFE", penwidth=2];
  "NtCreateEvent" -> "ObCreateObject";
  "NtCreateEvent" -> "KeInitializeEvent";
  "NtCreateEvent" -> "ObInsertObject";
  "NtWaitForSingleObject" -> "ObReferenceObjectByHandle";
  "NtWaitForSingleObject" -> "KeWaitForSingleObject";
  "KeWaitForSingleObject" -> "KiWaitSatisfyOther";
  "KeWaitForSingleObject" -> "KiInsertOrSignalTimer";
  "KeWaitForSingleObject" -> "KiSwapThread";
  "NtSetEvent" -> "ObReferenceObjectByHandle";
  "NtSetEvent" -> "KeSetEvent";
  "KeSetEvent" -> "KiLockDispatcherDatabase";
  "KeSetEvent" -> "KiWaitTestWithoutSideEffects";
  "KeSetEvent" -> "KiWaitTestSynchronizationObject";
  "KiWaitTestWithoutSideEffects" -> "KiUnwaitThread";
  "KiWaitTestSynchronizationObject" -> "KiUnwaitThread";
  "KiUnwaitThread" -> "KiUnlinkThread";
  "KiUnwaitThread" -> "KiReadyThread";
  "KiReadyThread" -> "KiInsertDeferredReadyList";
  "KeSetEvent" -> "KiUnlockDispatcherDatabase";
  "KiInsertDeferredReadyList" -> "KiProcessDeferredReadyList" [style=dashed, color="#B45309", label="asynchrone : traitement ultérieur"];
  "KiExitDispatcher" -> "KiProcessDeferredReadyList";
  "KiProcessDeferredReadyList" -> "KiDeferredReadyThread";
  "KiExitDispatcher" -> "KiSwapContext" [color="#7C3AED", label="ASM : si changement de contexte"];
  "KiDeferredReadyThread" -> "KiRequestDispatchInterrupt";
  "NtSetEvent" -> "ObDereferenceObject";
}
```

**Gestion des événements.** Exemple : T1 attend un auto-reset event initialement non signalé ; T2 appelle NtSetEvent. Si T1 est éligible, KiWaitTestSynchronizationObject retire son attente via KiUnwaitThread et le rend prêt. T1 reprend seulement lorsque planifié. Pour un manual-reset event, KiWaitTestWithoutSideEffects peut satisfaire plusieurs attentes. En cas de timeout ou wait alertable, le retour peut différer de STATUS_SUCCESS.

**Invariants et pièges.** Prévenir les lost wakeups en utilisant le protocole de wait et une condition protégée ; un signal n'est pas une file de messages ; tenir compte des waits multiples, timeout, APC, reset et races.

**Exercice de lecture.** Comparer KeSetEvent avec KeResetEvent/KeClearEvent ; lire les deux helpers de ki.h et les branches de KeWaitForSingleObject. Suivre T1 et T2 séparément.

---

<a id="16-hal"></a>

## HAL — Hardware Abstraction Layer : interface entre NT et la plateforme

**Problème technique.** Comment conserver un noyau commun à plusieurs machines alors que leurs contrôleurs d'interruptions, topologies multiprocesseurs, horloges, bus et mécanismes DMA diffèrent ? Comment traiter les événements matériels en conservant les invariants de synchronisation de NT ?

### Théorie : ce que la HAL abstrait (et ce qu'elle n'abstrait pas)

La HAL est une bibliothèque noyau distincte de NTOS dans la génération NT 5.2. Elle expose une interface de services à l'Executive, au Kernel et à certains pilotes. Elle ne constitue pas un micro-noyau séparé : les services s'exécutent en mode noyau, dans le contexte et à l'IRQL requis par leur contrat. Les pilotes de périphériques restent responsables de leur matériel et de leurs protocoles ; la HAL ne remplace ni les drivers, ni l'I/O Manager, ni le scheduler.

Dans le WRK, le [README](README.md) précise que les sources de la HAL ne sont pas incluses. Le code étudiable comprend notamment les appels depuis NTOS, les déclarations, les structures et les tables de dispatch. On peut donc descendre jusqu'à la **frontière ABI de la HAL**, mais pas inventer les fonctions privées Halp* ni les algorithmes internes du binaire hal.dll. Les nœuds matériels des graphes ci-dessous sont conceptuels.

| Domaine | Responsabilité | Interfaces visibles dans le WRK |
|---|---|---|
| Boot | Initialiser la plateforme par phases | HalInitSystem, HalReportResourceUsage |
| Interruptions | Traduire/configurer les vecteurs et activer les sources | HalVectorToIDTEntry, HalEnableSystemInterrupt, HalDisableSystemInterrupt |
| Multiprocesseur | Démarrer les CPU secondaires et leur envoyer des IPI | HalStartNextProcessor, HalRequestIpi |
| Temps | Lire l'horloge de la plateforme et exposer des services de timing | HalQueryRealTimeClock, HalSetTimeIncrement |
| Bus et ressources | Traduire des adresses de bus, accéder à la configuration selon le contrat historique | HalTranslateBusAddress, HalGetBusData |
| DMA | Exposer des interfaces d'adaptateur et de réservation de ressources | HalAllocateAdapterChannel, HalGetDmaAdapter |
| Firmware et erreurs matérielles | Interfaces de retour firmware, NMI et machine check selon architecture | HalReturnToFirmware, HalHandleNMI, HalHandleMcheck |

Les entrées déclarées dans hal.h ne sont pas nécessairement appelées sur chaque configuration. Certains noms Hal* sont des macros : dans ce WRK, HalGetDmaAlignmentRequirement() vaut 1L pour x86/amd64, et ne déclenche pas d'appel dans hal.dll.

La séparation est également **partielle** : NTOS contient du code dépendant du processeur (ke/amd64, ke/i386), notamment la gestion des trap frames, de la commutation de contexte et de certaines instructions privilégiées. Toute opération bas niveau ne passe donc pas par la HAL.

### Structures et interfaces à inspecter

- HAL_DISPATCH, HAL_PRIVATE_DISPATCH, HAL_DISPATCH_VERSION (3 dans ce header) : interfaces indirectes, versionnées ; ne pas assimiler toute routine Hal* à une entrée de table.
- KINTERRUPT, KIRQL, KTRAP_FRAME, IDT : vecteur d'interruption, priorité matérielle logique et contexte d'exécution.
- KPCR, KPRCB, KAFFINITY, KPROCESSOR_STATE : état et topologie des processeurs.
- LOADER_PARAMETER_BLOCK, TIME_FIELDS : initialisation et temps.
- ADAPTER_OBJECT, DMA_ADAPTER, WAIT_CONTEXT_BLOCK, DEVICE_DESCRIPTION : interface historique de DMA, description de périphérique et attente de ressources.

**Sources dans ce dépôt :**

- [inc/hal.h](WRK-v1.2/base/ntos/inc/hal.h) — déclarations, types, HAL_DISPATCH et macros.
- [init/initos.c](WRK-v1.2/base/ntos/init/initos.c) — initialisation par phases et horloge temps réel.
- [ke/amd64/allproc.c](WRK-v1.2/base/ntos/ke/amd64/allproc.c) — démarrage des processeurs.
- [ke/amd64/ipi.c](WRK-v1.2/base/ntos/ke/amd64/ipi.c) — requêtes interprocesseurs.
- [ke/amd64/intobj.c](WRK-v1.2/base/ntos/ke/amd64/intobj.c) — connexion et déconnexion d'interruptions.
- [ke/amd64/intsup.asm](WRK-v1.2/base/ntos/ke/amd64/intsup.asm) — dispatch assembleur et appel indirect de l'ISR.
- [io/iomgr/iosubs.c](WRK-v1.2/base/ntos/io/iomgr/iosubs.c) — allocation de canal DMA et création de device.
- [ke/dpcobj.c](WRK-v1.2/base/ntos/ke/dpcobj.c), [ke/dpcsup.c](WRK-v1.2/base/ntos/ke/dpcsup.c), [ke/eventobj.c](WRK-v1.2/base/ntos/ke/eventobj.c) — traitement différé et notification côté NTOS.

### Arborescence C : boot, SMP, interruptions et DMA

Les appels ci-dessous sont des branches sélectionnées relevées dans les fonctions appelantes. Les annotations « HAL externe » marquent la limite de visibilité. Les branches ne représentent pas un ordre d'exécution unique.

```text
KiInitializeKernel
└── ExpInitializeExecutive
    └── HalInitSystem                  [HAL externe, phase d'initialisation]

Phase1Initialization
└── Phase1InitializationDiscard
    ├── HalInitSystem                  [HAL externe]
    ├── HalQueryRealTimeClock          [HAL externe]
    ├── KeStartAllProcessors
    │   ├── HalIsHyperThreadingEnabled [HAL externe]
    │   └── HalStartNextProcessor      [HAL externe]
    ├── HalAllProcessorsStarted        [HAL externe]
    └── HalReportResourceUsage          [HAL externe]

KeConnectInterrupt                       [amd64]
├── HalVectorToIDTEntry
├── KeSetSystemAffinityThread
├── KiLockDispatcherDatabase
├── KeGetIdtHandlerAddress
├── KeRaiseIrql
├── HalEnableSystemInterrupt             [HAL externe]
├── KeSetIdtHandlerAddress
├── KeLowerIrql
└── KiUnlockDispatcherDatabase

KeDisconnectInterrupt                    [amd64]
├── HalVectorToIDTEntry
└── HalDisableSystemInterrupt            [HAL externe]

KiIpiSendRequest
└── HalRequestIpi                        [HAL externe, CPU cibles]

IoAllocateAdapterChannel
└── HalAllocateAdapterChannel            [HAL externe, callback possible]

IoCreateDevice
└── HalGetDmaAlignmentRequirement        [macro constante, pas appel HAL]

HalGetDmaAdapter                         [macro déclarée dans hal.h]
└── HALDISPATCH->HalGetDmaAdapter         [pointeur de fonction ; HAL externe]
```

### Graphe Graphviz — appels vers la HAL

Les feuilles orange représentent une interface de la HAL dont le corps n'est pas fourni. Les pointillés indiquent une relation architecturale, et non une chaîne d'appels observée. Le graphe suit principalement amd64.

```dot
digraph nt_16_hal_interfaces {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.65];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  subgraph cluster_ntos {
    label="NTOS : code WRK visible"; color="#94A3B8";
    "KiInitializeKernel"; "ExpInitializeExecutive"; "Phase1Initialization";
    "Phase1InitializationDiscard"; "KeStartAllProcessors";
    "KeConnectInterrupt"; "KeDisconnectInterrupt"; "KeSetIdtHandlerAddress";
    "KiIpiSendRequest"; "IoAllocateAdapterChannel"; "IoCreateDevice";
    "HalGetDmaAlignmentRequirement" [label="HalGetDmaAlignmentRequirement\nmacro = 1L (x86/amd64)"];
    "HalGetDmaAdapter" [label="HalGetDmaAdapter\nmacro (hal.h)"];
  }
  subgraph cluster_hal {
    label="Frontière HAL : corps externes / ABI"; color="#B45309";
    node [fillcolor="#FFF7ED", color="#B45309"];
    "HalInitSystem"; "HalQueryRealTimeClock"; "HalIsHyperThreadingEnabled";
    "HalStartNextProcessor"; "HalAllProcessorsStarted"; "HalReportResourceUsage";
    "HalVectorToIDTEntry"; "HalEnableSystemInterrupt"; "HalDisableSystemInterrupt";
    "HalRequestIpi"; "HalAllocateAdapterChannel"; "HALDISPATCH->HalGetDmaAdapter";
  }
  subgraph cluster_hardware {
    label="Matériel / firmware (conceptuel)"; color="#94A3B8";
    node [fillcolor="#F1F5F9", color="#64748B"];
    "Plateforme"; "RTC"; "CPU secondaires"; "Contrôleur IRQ / APIC";
    "Adaptateur DMA";
  }
  "KiInitializeKernel" -> "ExpInitializeExecutive";
  "ExpInitializeExecutive" -> "HalInitSystem";
  "Phase1Initialization" -> "Phase1InitializationDiscard";
  "Phase1InitializationDiscard" -> "HalInitSystem";
  "Phase1InitializationDiscard" -> "HalQueryRealTimeClock";
  "Phase1InitializationDiscard" -> "KeStartAllProcessors";
  "Phase1InitializationDiscard" -> "HalAllProcessorsStarted";
  "Phase1InitializationDiscard" -> "HalReportResourceUsage";
  "KeStartAllProcessors" -> "HalIsHyperThreadingEnabled";
  "KeStartAllProcessors" -> "HalStartNextProcessor";
  "KeConnectInterrupt" -> "HalVectorToIDTEntry";
  "KeConnectInterrupt" -> "HalEnableSystemInterrupt";
  "KeConnectInterrupt" -> "KeSetIdtHandlerAddress";
  "KeDisconnectInterrupt" -> "HalVectorToIDTEntry";
  "KeDisconnectInterrupt" -> "HalDisableSystemInterrupt";
  "KiIpiSendRequest" -> "HalRequestIpi";
  "IoAllocateAdapterChannel" -> "HalAllocateAdapterChannel";
  "IoCreateDevice" -> "HalGetDmaAlignmentRequirement" [label="macro"];
  "HalGetDmaAdapter" -> "HALDISPATCH->HalGetDmaAdapter" [style=dashed, color="#2563EB", label="indirect"];
  "HalInitSystem" -> "Plateforme" [style=dotted, color="#64748B", label="concept"];
  "HalQueryRealTimeClock" -> "RTC" [style=dotted, color="#64748B"];
  "HalStartNextProcessor" -> "CPU secondaires" [style=dotted, color="#64748B"];
  "HalEnableSystemInterrupt" -> "Contrôleur IRQ / APIC" [style=dotted, color="#64748B"];
  "HalDisableSystemInterrupt" -> "Contrôleur IRQ / APIC" [style=dotted, color="#64748B"];
  "HalRequestIpi" -> "Contrôleur IRQ / APIC" [style=dotted, color="#64748B"];
  "HalAllocateAdapterChannel" -> "Adaptateur DMA" [style=dotted, color="#64748B"];
  "HALDISPATCH->HalGetDmaAdapter" -> "Adaptateur DMA" [style=dotted, color="#64748B"];
}
```

### Comment les événements matériels sont gérés

1. **Configuration (C).** Dans KeConnectInterrupt, le vecteur est converti en index IDT avec HalVectorToIDTEntry. Le code configure les protections et l'entrée IDT ; HalEnableSystemInterrupt intervient sur le chemin d'activation. KeDisconnectInterrupt utilise HalDisableSystemInterrupt sur le chemin approprié.
2. **Arrivée d'une IRQ (matériel).** Le périphérique et le contrôleur d'interruptions déclenchent un événement CPU. Le vecteur mène à l'entrée IDT configurée. Le routage exact, l'acquittement et le masquage dépendent de la plateforme : le corps HAL correspondant n'est pas disponible ici.
3. **Dispatch (ASM).** Dans intsup.asm, KiInterruptDispatch invoque indirectement InServiceRoutine. Il existe plusieurs variantes de dispatch ; ne pas généraliser un chemin à toutes les IRQ.
4. **Travail différé (C).** L'ISR peut programmer un KDPC avec KeInsertQueueDpc. KiRetireDpcList traite ensuite la file et appelle le callback DPC. Un DPC peut terminer un IRP ou signaler un KEVENT selon le pilote.
5. **Réveil (C).** KeSetEvent peut satisfaire une attente ; KiUnwaitThread puis KiReadyThread rendent un thread éligible. Le scheduler, et non la HAL, décide quand ce thread reprend.
6. **IPI (autre flux).** KiIpiSendRequest appelle HalRequestIpi lorsque TargetSet est non nul. L'IPI est une interruption destinée à un ou plusieurs autres processeurs, pas un événement dispatcher. Elle sert à notifier une demande de travail interprocesseur ; les opérations effectivement effectuées dépendent de la requête.

### Graphe Graphviz — événements de la HAL au dispatcher

```dot
digraph nt_16_hal_events {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.32, ranksep=0.65];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "KeConnectInterrupt" -> "HalEnableSystemInterrupt";
  "KeConnectInterrupt" -> "KeSetIdtHandlerAddress";
  "HalEnableSystemInterrupt" [fillcolor="#FFF7ED", color="#B45309"];
  "HalEnableSystemInterrupt" -> "Contrôleur IRQ / APIC" [style=dotted, color="#64748B", label="configuration"];
  "KeSetIdtHandlerAddress" -> "IDT" [style=dotted, color="#64748B", label="écriture"];
  "Périphérique" -> "Contrôleur IRQ / APIC" [style=dotted, color="#64748B", label="IRQ"];
  "Contrôleur IRQ / APIC" -> "IDT" [style=dashed, color="#B45309", label="interruption CPU"];
  "IDT" -> "KiInterruptDispatch" [style=dotted, color="#64748B", label="entrée ASM / variante"];
  "KiInterruptDispatch" -> "ISR du pilote" [style=dashed, color="#2563EB", label="InServiceRoutine"];
  "ISR du pilote" -> "KeInsertQueueDpc" [style=dotted, color="#64748B", label="si nécessaire"];
  "KeInsertQueueDpc" -> "KiRequestSoftwareInterrupt";
  "KiRequestSoftwareInterrupt" -> "KiRetireDpcList" [style=dashed, color="#B45309", label="dispatch différé"];
  "KiRetireDpcList" -> "Routine DPC" [style=dashed, color="#2563EB", label="callback"];
  "Routine DPC" -> "KeSetEvent" [style=dotted, color="#64748B", label="si notification"];
  "Routine DPC" -> "IofCompleteRequest" [style=dotted, color="#64748B", label="si IRP terminé"];
  "KeSetEvent" -> "KiWaitTestWithoutSideEffects";
  "KeSetEvent" -> "KiWaitTestSynchronizationObject";
  "KiWaitTestWithoutSideEffects" -> "KiUnwaitThread";
  "KiWaitTestSynchronizationObject" -> "KiUnwaitThread";
  "KiUnwaitThread" -> "KiReadyThread";
  "KiReadyThread" -> "KiInsertDeferredReadyList";
  "KiInsertDeferredReadyList" -> "KiProcessDeferredReadyList" [style=dashed, color="#B45309", label="traitement ultérieur"];
  "KiProcessDeferredReadyList" -> "KiDeferredReadyThread";
  "KiIpiSendRequest" -> "HalRequestIpi";
  "HalRequestIpi" [fillcolor="#FFF7ED", color="#B45309"];
  "HalRequestIpi" -> "CPU cible" [style=dashed, color="#B45309", label="IPI, via matériel"];
}
```

### DMA : exemple d'une opération matérielle asynchrone

Le DMA permet à un périphérique de transférer des données entre le périphérique et la mémoire sans que le CPU copie chaque octet. Les adresses de bus, physiques et virtuelles ne sont pas interchangeables. Les ressources d'adaptateur et map registers sont gérées selon le contrat de DMA ; elles peuvent être limitées. Dans iosubs.c, IoAllocateAdapterChannel prépare un WAIT_CONTEXT_BLOCK et transmet la demande à HalAllocateAdapterChannel. Une routine d'exécution du driver peut être appelée lorsque les ressources sont disponibles ; cela ne signifie pas que le transfert DMA est déjà terminé. La fin du transfert peut être signalée par une IRQ ; le driver coordonne ensuite DPC, complétion d'IRP et libération des ressources.

Cette interface est historique : ne pas confondre PADAPTER_OBJECT et DMA_ADAPTER, ni attribuer au WRK une implémentation moderne d'IOMMU, de remapping DMA ou de MSI-X qui n'a pas été vérifiée.

### Invariants et pièges

- Ne pas confondre IRQ, vecteur IDT, IRQL, priorité de thread et privilège CPU : ce sont des notions distinctes.
- L'élévation d'IRQL sur un CPU ne protège pas à elle seule une structure partagée entre CPU ; les protections multiprocesseurs restent nécessaires.
- Une ISR ou un DPC ordinaire ne doit pas effectuer d'attente bloquante ; les données et le code utilisés doivent être compatibles avec l'IRQL.
- Une IPI n'est ni un APC, ni un événement KEVENT. Le timer matériel, les timers dispatcher et leurs DPC sont des niveaux différents.
- Un événement DMA de fin de transfert n'est pas nécessairement identique à la disponibilité du canal ni à la complétion utilisateur.
- La HAL n'est pas le scheduler, et un nom Hal* n'est pas une preuve d'appel réel dans hal.dll.

### Exercices de lecture

1. Dans hal.h, comparer les déclarations NTHALAPI avec les macros HalGetDmaAdapter et HalGetDmaAlignmentRequirement. Identifier HAL_DISPATCH_VERSION et les pointeurs de fonction.
2. Dans initos.c, relever les appels HalInitSystem, leurs phases et les vérifications de retour. Dans allproc.c, chercher HalStartNextProcessor et la gestion du contexte CPU.
3. Dans intobj.c, suivre KeConnectInterrupt et KeDisconnectInterrupt : verrouillage du dispatcher, choix de l'index IDT, activation/désactivation. Dans intsup.asm, localiser l'appel à InServiceRoutine.
4. Dans ipi.c, suivre KiIpiSendRequest jusqu'à HalRequestIpi et relever le test TargetSet.
5. Dans iosubs.c, suivre IoAllocateAdapterChannel et les champs WAIT_CONTEXT_BLOCK. Identifier le callback transmis à la HAL et distinguer l'allocation de ressources de la fin de DMA.
6. Pour approfondir sans inventer des corps absents, examiner les symboles autorisés d'une HAL correspondant à NT 5.2 avec WinDbg et comparer les signatures ; aucun débogage dynamique n'a été réalisé pour ce guide.

```bash
cd WRK-v1.2/base/ntos
rg -n 'HalInitSystem|HalQueryRealTimeClock|HalStartNextProcessor|HalRequestIpi' .
rg -n 'HalVectorToIDTEntry|HalEnableSystemInterrupt|HalDisableSystemInterrupt' ke
rg -n 'HAL_DISPATCH|HalGetDmaAdapter|HalGetDmaAlignmentRequirement|HalAllocateAdapterChannel' inc io
rg -n 'InServiceRoutine|KiInterruptDispatch' ke/amd64
```

**Conclusion.** La HAL constitue une frontière d'abstraction matérielle ; le traitement des événements traverse ensuite le code NTOS et les drivers. Le WRK permet d'analyser précisément les appels jusqu'à cette frontière, mais pas de reconstruire de façon fiable les fonctions internes de la HAL.

---

<a id="17-network"></a>

## Réseau — Winsock, AFD, TCP/IP, NDIS et I/O asynchrones

**Problème technique.** Comment transmettre des données entre processus et machines à travers des supports matériels différents, gérer des milliers de connexions concurrentes, absorber les différences de vitesse entre producteurs et consommateurs, et notifier les applications sans immobiliser un thread par paquet ?

### Théorie et périmètre historique du WRK

Le WRK v1.2 expose le noyau NT 5.2 (Windows Server 2003 SP1 / XP x64). Le [README](README.md) indique explicitement que les piles réseau et pilotes de périphériques ne sont pas fournis en source. On peut néanmoins étudier le socle NTOS qui leur permet de fonctionner : I/O Manager, Object Manager, mémoire, IRP, DMA, interruptions, DPC, APC et ports de complétion.

Le chemin classique d'un socket TCP/IP de cette génération comprend Winsock 2 (ws2_32.dll), un fournisseur Winsock (msafd.dll), AFD (afd.sys, Ancillary Function Driver), l'interface historique TDI vers le transport, tcpip.sys, ndis.sys (NDIS 5.x) et le miniport de carte réseau. Ce n'est pas une pile d'appels C unique ; les différentes couches communiquent par requêtes, callbacks, buffers et événements. Les noms externes sont des repères d'architecture ou d'API documentées, pas des corps de fonctions retrouvés dans le WRK.

| Couche | Rôle | Problème résolu |
|---|---|---|
| Winsock 2 / fournisseur SPI | socket, bind, listen, accept, connect, send, recv, WSASend, WSARecv | API portable au niveau application, multiplexage et opérations asynchrones |
| AFD | Endpoint socket côté noyau, interaction avec transport et I/O | Adaptation de l'API socket aux objets et requêtes NT |
| TDI | Interface historique client/transport en mode noyau | Découpler AFD et autres clients du transport |
| TCP / UDP | Transport entre endpoints | TCP : flux fiable ordonné, fenêtres, ACK, retransmissions ; UDP : datagrammes sans garantie de livraison |
| IP / ARP (IPv4) | Adressage, routage, résolution du prochain saut sur un lien approprié | Acheminer les paquets entre réseaux |
| NDIS 5.x | Interface protocole / miniport, buffers, indications et callbacks | Découpler protocoles et cartes réseau |
| Miniport NIC | Piloter la carte, DMA, descripteurs RX/TX, interruptions | Transférer les trames entre mémoire et matériel |

**Attention aux générations.** TDI et NDIS_PACKET / NDIS_BUFFER sont des notions historiques pertinentes pour NT 5.2. NDIS 6, NET_BUFFER_LIST et Windows Filtering Platform (WFP) appartiennent à des générations ultérieures ; ne pas supposer que leurs implémentations se trouvent dans ce WRK. WSK est également une interface postérieure à la génération étudiée. Les modèles de filtres et de pare-feu historiques diffèrent des modèles modernes. SMB/redirecteur de fichiers, HTTP.sys et d'autres clients noyau ne passent pas nécessairement par Winsock/AFD.

### Structures et files d'attente

| Structure | Où l'étudier | Utilité |
|---|---|---|
| FILE_OBJECT, HANDLE | WRK : Ob et Io | Référencer une ressource I/O, vérifier les droits et gérer sa durée de vie |
| IRP, IO_STACK_LOCATION, IO_STATUS_BLOCK | WRK : I/O Manager | Transporter une requête et son résultat entre couches |
| MDL | WRK : Mm et Io | Décrire des pages mémoire ; verrouillage selon le chemin I/O |
| KEVENT, KAPC, KDPC, KINTERRUPT | WRK : Ke/Ki | Notifier, différer ou traiter les événements |
| KQUEUE, KWAIT_BLOCK, KTHREAD | WRK : Ke/Ki | File de complétion, mise en attente et réveil |
| OVERLAPPED / WSABUF | API Winsock/Win32 externe | Décrire une opération et les buffers utilisateur |
| Endpoint AFD, état TCP, files RX/TX | Pile réseau externe | Connexions, données reçues, retransmissions et débit |
| NDIS_PACKET, NDIS_BUFFER | NDIS 5.x externe | Descripteurs de paquets/buffers et ownership |
| Descripteurs DMA RX/TX | Miniport / matériel externe | Transfert asynchrone entre carte et mémoire |

TCP garantit un flux d'octets, pas les frontières des messages envoyés par l'application. Un recv peut retourner moins d'octets que demandé. Une complétion d'envoi signifie que le contrat local d'envoi est satisfait, pas que l'application distante a lu les données. Un ACK TCP n'est pas une notification de lecture applicative. La disponibilité d'un paquet réseau, la satisfaction d'une requête socket et la complétion d'une I/O sont des événements différents.

### Sources vérifiées dans le WRK

- [io/iomgr/devctrl.c](WRK-v1.2/base/ntos/io/iomgr/devctrl.c) — NtDeviceIoControlFile.
- [io/iomgr/internal.c](WRK-v1.2/base/ntos/io/iomgr/internal.c) — IopXxxControlFile, IopSynchronousServiceTail, IopCompleteRequest.
- [io/iomgr/create.c](WRK-v1.2/base/ntos/io/iomgr/create.c), [io/iomgr/read.c](WRK-v1.2/base/ntos/io/iomgr/read.c), [io/iomgr/write.c](WRK-v1.2/base/ntos/io/iomgr/write.c) — opérations natives génériques.
- [io/iomgr/iosubs.c](WRK-v1.2/base/ntos/io/iomgr/iosubs.c) — IofCallDriver, IofCompleteRequest, IopfCompleteRequest.
- [io/iomgr/complete.c](WRK-v1.2/base/ntos/io/iomgr/complete.c) — NtCreateIoCompletion, NtRemoveIoCompletion, NtSetIoCompletion, IoSetIoCompletion.
- [ob/obref.c](WRK-v1.2/base/ntos/ob/obref.c), [ob/obwait.c](WRK-v1.2/base/ntos/ob/obwait.c) — références et attente sur handles.
- [ke/queueobj.c](WRK-v1.2/base/ntos/ke/queueobj.c), [ke/wait.c](WRK-v1.2/base/ntos/ke/wait.c), [ke/waitsup.c](WRK-v1.2/base/ntos/ke/waitsup.c), [ke/thredsup.c](WRK-v1.2/base/ntos/ke/thredsup.c) — files, attente et ordonnancement.
- [ke/amd64/intsup.asm](WRK-v1.2/base/ntos/ke/amd64/intsup.asm), [ke/dpcobj.c](WRK-v1.2/base/ntos/ke/dpcobj.c), [ke/dpcsup.c](WRK-v1.2/base/ntos/ke/dpcsup.c) — interruption et DPC.
- [ke/eventobj.c](WRK-v1.2/base/ntos/ke/eventobj.c), [ke/apcobj.c](WRK-v1.2/base/ntos/ke/apcobj.c), [ke/ki.h](WRK-v1.2/base/ntos/ke/ki.h) — notification et APC.

### Arborescence 1 — du socket à une requête de contrôle NT

Exemple de chemin possible pour une opération socket du fournisseur Microsoft. L'appel natif exact et le code IOCTL dépendent de l'opération et de la version d'AFD, absente du dépôt. Le graphe ne prétend pas résoudre les fonctions internes du fournisseur ou du transport. IopXxxControlFile comporte notamment un chemin Fast I/O et un chemin IRP, qui sont alternatifs.

```text
WSASend / WSARecv / connect (Winsock, externe)
└── Fournisseur Winsock / AFD (externe, frontière)
    └── NtDeviceIoControlFile (exemple de service natif)
        └── IopXxxControlFile
            ├── ObReferenceObjectByHandle
            │   ├── ExMapHandleToPointerEx
            │   └── SeComputeDeniedAccesses
            ├── IoGetRelatedDeviceObject
            ├── SeComputeGrantedAccesses
            ├── FastIoDeviceControl [callback, si disponible]
            ├── IopAllocateIrp
            ├── IoGetNextIrpStackLocation
            ├── IoAllocateMdl [selon méthode]
            ├── IopProbeAndLockPages [selon méthode]
            ├── IopSynchronousServiceTail
            │   ├── IopQueueThreadIrp
            │   ├── IoCallDriver
            │   │   └── IofCallDriver
            │   │       ├── pIofCallDriver [indirect, instrumentation]
            │   │       └── IopfCallDriver
            │   │           └── MajorFunction [dispatch conceptuel]
            │   ├── IopCompleteRequest [branche de complétion]
            │   └── KeWaitForSingleObject [si nécessaire]
            ├── KeSetEvent [branche Fast I/O]
            └── IoSetIoCompletion [branche Fast I/O]
```

NtCreateFile → IoCreateFile, NtReadFile et NtWriteFile sont d'autres services I/O natifs visibles dans WRK ; ne pas en déduire qu'un send ou recv utilise systématiquement un IRP_MJ_WRITE ou IRP_MJ_READ. Les opérations AFD peuvent utiliser des IOCTL privés et des chemins internes. Dans IopXxxControlFile, relever la sélection des méthodes de transfert, les tests de droits et les branches de complétion.

### Graphe Graphviz — pile réseau et frontière NTOS

```dot
digraph nt_17_network_stack {
  graph [rankdir=TB, bgcolor="white", pad=0.25, nodesep=0.35, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  subgraph cluster_external {
    label="Architecture réseau historique : composants hors WRK"; color="#B45309";
    node [fillcolor="#FFF7ED", color="#B45309"];
    "Application" -> "Winsock 2 (ws2_32.dll)" [style=dotted, label="API"];
    "Winsock 2 (ws2_32.dll)" -> "Fournisseur SPI (msafd.dll)" [style=dotted];
    "Fournisseur SPI (msafd.dll)" -> "AFD (afd.sys)" [style=dotted, label="requêtes natives / IOCTL possibles"];
    "AFD (afd.sys)" -> "TDI" [style=dotted];
    "TDI" -> "TCP/IP (tcpip.sys)" [style=dotted];
    "TCP/IP (tcpip.sys)" -> "NDIS 5.x (ndis.sys)" [style=dotted];
    "NDIS 5.x (ndis.sys)" -> "Miniport NIC" [style=dotted, label="callbacks"];
    "Miniport NIC" -> "Carte réseau" [style=dotted, label="DMA / registres"];
  }
  subgraph cluster_wrk {
    label="Socle NTOS : appels C vérifiés"; color="#45627C";
    "NtDeviceIoControlFile" -> "IopXxxControlFile";
    "IopXxxControlFile" -> "ObReferenceObjectByHandle";
    "IopXxxControlFile" -> "IoGetRelatedDeviceObject";
    "IopXxxControlFile" -> "FastIoDeviceControl" [style=dashed, color="#2563EB", label="callback"];
    "IopXxxControlFile" -> "IopAllocateIrp";
    "IopXxxControlFile" -> "IoAllocateMdl";
    "IopXxxControlFile" -> "IopProbeAndLockPages";
    "IopXxxControlFile" -> "IopSynchronousServiceTail";
    "IopSynchronousServiceTail" -> "IoCallDriver";
    "IoCallDriver" -> "IofCallDriver";
    "IofCallDriver" -> "IopfCallDriver";
    "IopSynchronousServiceTail" -> "KeWaitForSingleObject";
    "IopXxxControlFile" -> "IoSetIoCompletion";
  }
  "Fournisseur SPI (msafd.dll)" -> "NtDeviceIoControlFile" [style=dotted, color="#64748B", label="exemple de frontière syscall"];
  "IopfCallDriver" -> "AFD (afd.sys)" [style=dashed, color="#2563EB", label="si device cible AFD, dispatch"];
}
```

### Arborescence 2 — réception, DMA, interruption et traitement différé

Le matériel peut écrire des trames dans des buffers RX préparés par le miniport. Le pilote gère les descripteurs, leur ownership et le recyclage ; la carte peut signaler une interruption pour plusieurs paquets. L'ISR peut demander un DPC ; des modèles de miniport et stratégies de coalescence différents modifient ce flux. Dans NDIS 5.x, NdisMIndicateReceivePacket est un exemple documenté d'indication vers les protocoles liés, dont ProtocolReceivePacket est un callback possible. Ce n'est pas le seul chemin RX.

```text
NIC RX / DMA (externe)
└── IRQ / IDT [transition matérielle]
    └── KiInterruptDispatch [ASM]
        └── InServiceRoutine [callback indirect, ISR]
            └── KeInsertQueueDpc [si le pilote ou NDIS le demande]
                ├── KiSelectDpcData
                ├── KiAcquireSpinLock
                ├── KiRequestSoftwareInterrupt
                └── KiSendSoftwareInterrupt [autre CPU selon branche]

Traitement différé
└── KiRetireDpcList
    └── Routine DPC [callback]
        └── Miniport / NDIS 5.x [externe]
            └── NdisMIndicateReceivePacket [exemple d'API externe]
                └── ProtocolReceivePacket [callback externe possible]
                    └── TCP/IP / TDI / AFD [relations conceptuelles]
                        └── Satisfaction éventuelle d'une requête socket
                            └── IofCompleteRequest [si IRP terminé]
```

Si aucune réception applicative n'est en attente, les données peuvent être mises en file par la pile réseau ou abandonnées selon le protocole et les ressources. TCP utilise notamment des fenêtres, des acquittements et des retransmissions ; UDP ne fournit pas ces garanties. Les traitements de temporisation (RTO, keepalive, etc.) sont des fonctions du transport externe. Les timers et DPC du noyau sont des primitives possibles, pas une preuve d'une chaîne interne de tcpip.sys.

### Graphe Graphviz — réception et événements matériels

```dot
digraph nt_17_network_rx {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.32, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "NIC / DMA RX" [fillcolor="#FFF7ED"];
  "NIC / DMA RX" -> "IRQ / IDT" [style=dotted, color="#64748B"];
  "IRQ / IDT" -> "KiInterruptDispatch" [style=dotted, label="ASM"];
  "KiInterruptDispatch" -> "ISR" [style=dashed, color="#2563EB", label="InServiceRoutine"];
  "ISR" -> "KeInsertQueueDpc" [style=dotted, color="#64748B", label="si nécessaire"];
  "KeInsertQueueDpc" -> "KiSelectDpcData";
  "KeInsertQueueDpc" -> "KiRequestSoftwareInterrupt";
  "KeInsertQueueDpc" -> "KiSendSoftwareInterrupt";
  "KiRequestSoftwareInterrupt" -> "KiRetireDpcList" [style=dashed, color="#B45309", label="différé"];
  "KiRetireDpcList" -> "Routine DPC" [style=dashed, color="#2563EB", label="callback"];
  subgraph cluster_net {
    label="Miniport et pile réseau : hors WRK"; color="#B45309";
    node [fillcolor="#FFF7ED", color="#B45309"];
    "Miniport / NDIS 5.x" -> "NdisMIndicateReceivePacket" [style=dotted, label="exemple RX"];
    "NdisMIndicateReceivePacket" -> "ProtocolReceivePacket" [style=dashed, color="#2563EB", label="via NDIS, callback possible"];
    "ProtocolReceivePacket" -> "TCP/IP / TDI / AFD" [style=dotted];
    "TCP/IP / TDI / AFD" -> "File RX socket" [style=dotted, label="si données disponibles"];
  }
  "Routine DPC" -> "Miniport / NDIS 5.x" [style=dotted, color="#64748B"];
  "File RX socket" -> "IofCompleteRequest" [style=dotted, color="#64748B", label="si requête satisfaite"];
}
```

### Arborescence 3 — complétion de socket et I/O Completion Ports (IOCP)

Les sockets overlapped permettent de poster une réception ou un envoi qui se termine plus tard. Selon la configuration, le résultat peut être notifié par un événement, une routine de complétion (APC utilisateur dans les conditions prévues) ou un port IOCP. Un port permet à plusieurs workers d'attendre des complétions et limite le nombre de threads actifs associés à la file ; il ne crée pas automatiquement le pool de workers. Le paquet de complétion IOCP représente le résultat d'une opération I/O, pas un paquet Ethernet ou IP.

Dans internal.c, IopCompleteRequest contient les chemins KeSetEvent (UserEvent / FILE_OBJECT.Event), KeInsertQueueApc et KeInsertQueue (port de complétion). Ce sont des branches dépendantes de la requête ; les notifications ne se produisent pas toutes systématiquement. Dans complete.c, NtCreateIoCompletion crée un objet initialisé par KeInitializeQueue ; NtRemoveIoCompletion référence l'objet et appelle KeRemoveQueue. NtSetIoCompletion permet également de poster une complétion explicitement, via IoSetIoCompletion.

```text
IofCompleteRequest
└── pIofCompleteRequest [pointeur]
    └── IopfCompleteRequest [implémentation normale]
        ├── CompletionRoutine [callback par couche]
        ├── KeSetEvent [certains chemins]
        ├── KeInitializeApc
        └── KeInsertQueueApc
            └── KiInsertQueueApc
                └── IopCompleteRequest [APC différée, selon chemin]
                    ├── RtlCopyMemory [selon buffers]
                    ├── IoFreeMdl
                    ├── KeSetEvent
                    │   ├── KiWaitTestWithoutSideEffects
                    │   └── KiWaitTestSynchronizationObject
                    │       └── KiUnwaitThread
                    │           └── KiReadyThread
                    ├── KeInsertQueueApc [notification selon branche]
                    ├── KeInsertQueue [port IOCP]
                    │   └── KiInsertQueue
                    │       └── KiReadyThread [si waiter éligible]
                    └── IoFreeIrp

NtCreateIoCompletion
├── ObCreateObject
├── KeInitializeQueue
└── ObInsertObject

GetQueuedCompletionStatus [Win32 externe]
└── NtRemoveIoCompletion [service natif correspondant]
    ├── ObReferenceObjectByHandle
    ├── KeRemoveQueue
    │   ├── KiActivateWaiterQueue
    │   ├── KiInsertOrSignalTimer [si attente temporisée]
    │   └── KiSwapThread [si attente nécessaire]
    ├── IoFreeIrp / IopFreeMiniPacket [selon type de paquet]
    └── ObDereferenceObject

NtSetIoCompletion
└── IoSetIoCompletion
    └── KeInsertQueue
        └── KiInsertQueue
            └── KiReadyThread
```

### Graphe Graphviz — IOCP et réveil des workers

```dot
digraph nt_17_network_iocp {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.32, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "IRP socket terminé (externe)" [fillcolor="#FFF7ED"];
  "IRP socket terminé (externe)" -> "IofCompleteRequest" [style=dotted, color="#64748B"];
  "IofCompleteRequest" -> "pIofCompleteRequest" [style=dashed, color="#2563EB", label="indirect"];
  "pIofCompleteRequest" -> "IopfCompleteRequest" [style=dashed, color="#2563EB"];
  "IopfCompleteRequest" -> "CompletionRoutine" [style=dashed, color="#2563EB", label="callback"];
  "IopfCompleteRequest" -> "KeSetEvent";
  "IopfCompleteRequest" -> "KeInitializeApc";
  "IopfCompleteRequest" -> "KeInsertQueueApc";
  "KeInsertQueueApc" -> "KiInsertQueueApc";
  "KiInsertQueueApc" -> "IopCompleteRequest" [style=dashed, color="#B45309", label="APC différée"];
  "IopCompleteRequest" -> "KeSetEvent" [label="selon branche"];
  "IopCompleteRequest" -> "KeInsertQueue" [label="port associé"];
  "IopCompleteRequest" -> "KeInsertQueueApc" [label="notification selon branche"];
  "IopCompleteRequest" -> "IoFreeIrp";
  "KeSetEvent" -> "KiWaitTestWithoutSideEffects";
  "KeSetEvent" -> "KiWaitTestSynchronizationObject";
  "KiWaitTestWithoutSideEffects" -> "KiUnwaitThread";
  "KiWaitTestSynchronizationObject" -> "KiUnwaitThread";
  "KiUnwaitThread" -> "KiReadyThread";
  "NtCreateIoCompletion" -> "ObCreateObject";
  "NtCreateIoCompletion" -> "KeInitializeQueue";
  "NtCreateIoCompletion" -> "ObInsertObject";
  "NtSetIoCompletion" -> "IoSetIoCompletion";
  "IoSetIoCompletion" -> "KeInsertQueue";
  "KeInsertQueue" -> "KiInsertQueue";
  "KiInsertQueue" -> "KiReadyThread" [label="si waiter éligible"];
  "KiReadyThread" -> "KiInsertDeferredReadyList";
  "GetQueuedCompletionStatus (externe)" -> "NtRemoveIoCompletion" [style=dotted, color="#64748B"];
  "NtRemoveIoCompletion" -> "ObReferenceObjectByHandle";
  "NtRemoveIoCompletion" -> "KeRemoveQueue";
  "KeRemoveQueue" -> "KiActivateWaiterQueue";
  "KeRemoveQueue" -> "KiSwapThread" [label="si attente"];
  "KiInsertDeferredReadyList" -> "Worker Ready puis Running" [style=dashed, color="#B45309", label="scheduler, si sélectionné"];
  "Worker Ready puis Running" -> "Résultat I/O utilisateur" [style=dotted, color="#64748B"];
}
```

### Scénario de bout en bout : serveur TCP asynchrone

1. Un serveur crée un socket, l'associe à un port IOCP et poste WSARecv avec OVERLAPPED et des buffers valides. Une opération qui retourne WSA_IO_PENDING est engagée mais non terminée ; une complétion immédiate est aussi possible.
2. Un worker appelle GetQueuedCompletionStatus. Côté NT, NtRemoveIoCompletion → KeRemoveQueue peut mettre le worker en attente si aucun paquet de complétion ne peut lui être remis.
3. Une trame arrive sur la NIC. Le miniport traite la réception, éventuellement après IRQ et DPC, puis indique les données à NDIS. Le transport vérifie et réassemble les données selon le protocole. AFD satisfait éventuellement la réception postée.
4. Si une requête IRP se termine, IofCompleteRequest déclenche le mécanisme de complétion. Selon le chemin, IopCompleteRequest peut insérer un paquet dans la KQUEUE du port.
5. KiInsertQueue peut satisfaire une attente et rendre un worker Ready. Le scheduler choisit quand il devient Running. Le worker reçoit les informations de complétion (statut, octets transférés, contexte de l'opération), traite les données puis peut poster une nouvelle réception.
6. Si la connexion se ferme ou si une opération est annulée, le statut de complétion doit être traité. Il faut maintenir les buffers et le contexte d'opération valides jusqu'à la complétion finale, même si la fermeture a été demandée.

Ce scénario représente un chemin possible, sans affirmer que chaque paquet reçu déclenche une IRQ, un IRP ou un réveil. IOCP peut traiter plusieurs opérations par worker et découple la production de complétions de leur consommation.

### Readiness, completion et backpressure

| Événement | Signification | Précaution |
|---|---|---|
| select / WSAEventSelect / FD_READ | Disponibilité signalée pour une opération | L'état peut changer avant la lecture ; vérifier le résultat |
| WSA_IO_PENDING | Opération overlapped engagée | Attendre la complétion et conserver les buffers |
| KEVENT | Objet dispatcher signalé | Notification binaire, pas compteur de paquets |
| APC de complétion utilisateur | Callback dans le contexte approprié | Respecter les conditions de délivrance / attente alertable |
| IOCP | Résultat d'une opération ou paquet posté explicitement | Consommer et vérifier le statut de chaque complétion |
| IRQ NIC | Événement matériel | Ne correspond pas forcément à un seul paquet |
| ACK TCP | Acquittement transport | Ne prouve pas la lecture par l'application distante |

Le backpressure évite que les files croissent sans limite : capacité des buffers, débit de lecture, fenêtre de réception TCP, limites de connexions et nombre d'opérations en cours doivent être maîtrisés. Pour UDP, une surcharge peut entraîner des pertes. Le timeout d'un wait IOCP n'annule pas par lui-même une I/O réseau. Les erreurs, annulations, EOF TCP et completions partielles font partie du fonctionnement normal à gérer.

### Invariants et exercices de lecture

- Respecter les droits associés au handle et les vérifications de PreviousMode ; ne pas traiter un IOCTL comme un appel de confiance.
- Respecter les contrats d'ownership des IRP, buffers, MDL et descripteurs réseau. Une complétion ne doit être effectuée qu'une fois ; une completion routine peut interrompre temporairement la remontée.
- Éviter les attentes bloquantes dans une ISR ou un DPC ordinaire. Ne pas confondre priorité de thread, IRQL et priorité de traitement réseau.
- Ne pas confondre événements de readiness, complétion, ACK transport et réception de trame.
- Dans IopXxxControlFile, comparer FastIoDeviceControl et allocation d'IRP. Identifier les branches buffered/direct/neither et les vérifications d'accès.
- Dans IopCompleteRequest, localiser les appels KeSetEvent, KeInsertQueueApc et KeInsertQueue ; déterminer à partir de quelles conditions chaque notification est choisie.
- Dans complete.c et queueobj.c, suivre NtCreateIoCompletion, NtRemoveIoCompletion, KeRemoveQueue et KiInsertQueue ; repérer les listes, le compteur de concurrence, le timeout et KiReadyThread.
- Comparer le chemin d'une réception bloquante et d'un serveur IOCP ; dessiner séparément le thread demandeur, le DPC et le worker. Le débogage dynamique n'a pas été effectué pour ce guide.

```bash
cd WRK-v1.2/base/ntos
rg -n 'NtDeviceIoControlFile|IopXxxControlFile|FastIoDeviceControl' io
rg -n 'IopCompleteRequest|IoSetIoCompletion|NtRemoveIoCompletion' io
rg -n 'KeInsertQueue|KeRemoveQueue|KiInsertQueue|KiReadyThread' ke
rg -n 'KiInterruptDispatch|KeInsertQueueDpc|KiRetireDpcList' ke
```

### Références externes (compléments, pas preuves du code WRK)

- [Architecture réseau NT — Network Programming for Microsoft Windows](https://flylib.com/books/en/1.403.1.19/1/) : architecture Winsock, AFD, TDI.
- [Microsoft Learn — NdisMIndicateReceivePacket (historique)](https://learn.microsoft.com/en-us/previous-versions/windows/hardware/network/ff553533%28v%3Dvs.85%29).
- [Microsoft Learn — WSARecv](https://learn.microsoft.com/fr-fr/windows/win32/api/winsock2/nf-winsock2-wsarecv).
- [Microsoft Learn — I/O Completion Ports](https://learn.microsoft.com/en-us/windows/desktop/fileio/i-o-completion-ports).
- [Microsoft Learn — Winsock Network Protocol Support in Windows](https://learn.microsoft.com/en-us/windows/win32/winsock/network-protocol-support-in-windows).

**Conclusion.** La pile réseau est extérieure au WRK, mais le mécanisme générique qui transforme une demande en I/O asynchrone, puis en notification et en reprise de thread, est visible dans NTOS. C'est cette frontière qui permet d'étudier le réseau sans attribuer au dépôt des fonctions d'AFD, de TCP/IP ou de NDIS qu'il ne contient pas.

---

<a id="18-storage"></a>

## Stockage — disques, partitions, volumes, systèmes de fichiers et I/O

**Problème technique.** Comment présenter des supports de stockage hétérogènes comme des volumes et fichiers, traduire un offset logique en requête de blocs, gérer la concurrence et les erreurs matérielles, et garantir une complétion correcte malgré les délais d'accès et les écritures différées ?

### Théorie : distinguer disque, partition, volume et système de fichiers

Un disque physique expose des blocs logiques (LBA). Une partition délimite un intervalle de blocs sur un disque ; un volume est une unité logique de stockage qui peut être construite à partir d'une ou plusieurs régions. Le système de fichiers organise fichiers, répertoires, métadonnées et allocation de clusters dans un volume. La lettre C: est un nom de montage dans l'espace de noms NT, non un disque physique. Un volume peut n'avoir aucune lettre ou être accessible par un autre point de montage.

| Couche | Fonction | Exemples historiques NT 5.2 |
|---|---|---|
| API utilisateur | Ouverture, lecture, écriture, flush | CreateFile, ReadFile, WriteFile, FlushFileBuffers |
| Executive NT | Handles, sécurité, requêtes I/O, cache et mémoire | Ob, Io, Cc, Mm |
| Système de fichiers | Traduction d'offset de fichier, allocation, métadonnées, journalisation selon FS | NTFS, FAT, RAW |
| Volume / partition | Étendues logiques, montage, traduction de régions | Gestionnaires de volumes et partitions |
| Classe disque | Requêtes de stockage communes, informations de géométrie | disk.sys, classpnp.sys |
| Port / miniport | Interface vers contrôleur et périphérique | atapi.sys ou SCSIport/Storport et miniport selon matériel |
| Contrôleur / disque | DMA, commandes, files, erreurs, cache matériel | ATA/SATA, SCSI, HDD, SSD selon support |

Le WRK correspond à NT 5.2, pas au stockage des Windows modernes. NTFS, FAT, les pilotes disque/volume/port et la HAL matérielle ne sont pas fournis en source par ce kit ; les fichiers RAW et fstub sont des exceptions importantes présentes dans ce dépôt. Les composants externes sont des repères d'architecture. Les couches effectivement traversées dépendent du type de disque et des filtres. NVMe natif, Storage Spaces et ReFS ne font pas partie de cette implémentation historique.

### Structures C et unités à maîtriser

| Structure | Rôle |
|---|---|
| DEVICE_OBJECT / DRIVER_OBJECT | Objets de périphérique et table de dispatch des pilotes |
| FILE_OBJECT | Instance ouverte, offset, événements et contexte de FS |
| VPB (Volume Parameter Block) | Liaison entre device réel et device du système de fichiers monté |
| IRP / IO_STACK_LOCATION / IO_STATUS_BLOCK | Requête, paramètres par couche et résultat |
| MDL | Description de pages physiques associées à des buffers |
| DISK_GEOMETRY / PARTITION_INFORMATION / DRIVE_LAYOUT_INFORMATION | Géométrie historique, plages de partition et type |
| PARTITION_INFORMATION_EX | Information étendue, distinction MBR/GPT |
| VCB (RAW) | Contexte de volume du système de fichiers RAW |
| SECTION_OBJECT_POINTERS / CONTROL_AREA / MMPTE / MMPFN | Relation fichiers, sections, cache et pages résidentes |
| KEVENT / KDPC / KAPC | Synchronisation, traitement différé et complétion |

Un secteur logique est l'unité d'adressage du support ; le secteur physique est une granularité matérielle, et un cluster est une unité d'allocation du système de fichiers. Ne pas supposer que ces tailles sont identiques ni toujours égales à 512 octets. LBA est un indice de bloc, tandis que les offsets de fichier ou de périphérique dans les IRP sont exprimés en octets. Les anciens champs CHS sont des informations historiques, pas un modèle universel de la géométrie réelle des disques.

### Sources à lire dans ton dépôt

- [fstub/drivesup.c](WRK-v1.2/base/ntos/fstub/drivesup.c) — lecture/écriture des tables de partition, requêtes de géométrie, lettres de lecteur.
- [fstub/drivesup.h](WRK-v1.2/base/ntos/fstub/drivesup.h), [fstub/haldisp.h](WRK-v1.2/base/ntos/fstub/haldisp.h) — interfaces et structures historiques.
- [io/iomgr/ioinit.c](WRK-v1.2/base/ntos/io/iomgr/ioinit.c) — démarrage des pilotes et attribution de lettres.
- [io/iomgr/internal.c](WRK-v1.2/base/ntos/io/iomgr/internal.c) — IopMountVolume, IopMountInitializeVpb, IopCompleteRequest.
- [io/iomgr/iosubs.c](WRK-v1.2/base/ntos/io/iomgr/iosubs.c) — IRP synchrones, pagination, dispatch et DMA.
- [io/iomgr/read.c](WRK-v1.2/base/ntos/io/iomgr/read.c), [io/iomgr/write.c](WRK-v1.2/base/ntos/io/iomgr/write.c) — services natifs.
- [raw/rawinit.c](WRK-v1.2/base/ntos/raw/rawinit.c), [raw/rawdisp.c](WRK-v1.2/base/ntos/raw/rawdisp.c), [raw/fsctrl.c](WRK-v1.2/base/ntos/raw/fsctrl.c), [raw/readwrit.c](WRK-v1.2/base/ntos/raw/readwrit.c), [raw/rawstruc.h](WRK-v1.2/base/ntos/raw/rawstruc.h) — RAW, montage et transfert d'IRP.
- [cache/copysup.c](WRK-v1.2/base/ntos/cache/copysup.c), [cache/cachesub.c](WRK-v1.2/base/ntos/cache/cachesub.c), [cache/lazyrite.c](WRK-v1.2/base/ntos/cache/lazyrite.c) — cache et flush.
- [mm/mmfault.c](WRK-v1.2/base/ntos/mm/mmfault.c), [mm/pagfault.c](WRK-v1.2/base/ntos/mm/pagfault.c), [mm/flushsec.c](WRK-v1.2/base/ntos/mm/flushsec.c), [mm/modwrite.c](WRK-v1.2/base/ntos/mm/modwrite.c) — lecture et écriture de pages.
- [ke/eventobj.c](WRK-v1.2/base/ntos/ke/eventobj.c), [ke/wait.c](WRK-v1.2/base/ntos/ke/wait.c), [ke/waitsup.c](WRK-v1.2/base/ntos/ke/waitsup.c) — attentes et notifications.

### 1. Découverte des disques, partitions et lettres de lecteur

Le MBR historique contient une table de quatre entrées de partition primaires et une signature 0x55AA (octets 55 AA à la fin de la structure MBR). Une partition étendue peut contenir une chaîne d'EBR. GPT utilise des en-têtes et tables d'entrées, des GUID, des CRC et une copie de secours ; le MBR protecteur limite le risque d'interprétation par les anciens outils. Une signature seule ne garantit pas la validité des plages : bornes, chevauchements, tailles et erreurs de lecture comptent.

Dans drivesup.c, IoReadPartitionTable et HalExamineMBR sont des fonctions effectivement implémentées dans le WRK, malgré le préfixe Hal du second nom. Elles construisent des IRP_MJ_READ et peuvent attendre une complétion. IoWritePartitionTable et IoSetPartitionInformation contiennent des chemins de modification de tables historiques. HalpGetFullGeometry et HalpQueryDriveLayout utilisent des IOCTL disque ; HalpQueryPartitionType consulte notamment IOCTL_DISK_GET_PARTITION_INFO_EX et contient un test PARTITION_STYLE_GPT. Il ne faut pas assimiler cette prise en compte du type GPT à un parseur GPT complet dans IoReadPartitionTable.

IoAssignDriveLetters s'appuie sur le gestionnaire de montage, notamment HalpSetMountLetter, qui construit un IOCTL_MOUNTMGR_CREATE_POINT. Les autres chemins traitent l'attribution automatique ou la recherche d'une lettre. Le gestionnaire de montage externe conserve ses propres données ; le nom de montage est distinct du contenu de la table de partition.

### Arborescence C — découverte et partitions

```text
IoInitSystem
├── IopInitializeBootDrivers
├── IopInitializeSystemDrivers
└── IoAssignDriveLetters
    ├── HalpQueryDriveLayout
    │   ├── IoGetDeviceObjectPointer
    │   ├── IoBuildDeviceIoControlRequest
    │   ├── IoCallDriver
    │   └── KeWaitForSingleObject
    ├── HalpQueryPartitionType
    │   └── IoBuildDeviceIoControlRequest
    ├── HalpSetMountLetter
    │   ├── IoBuildDeviceIoControlRequest [MOUNTMGR_CREATE_POINT]
    │   ├── IoCallDriver
    │   └── KeWaitForSingleObject
    └── IoCreateSymbolicLink

IoReadPartitionTable
├── HalExamineMBR [implémenté dans fstub]
│   ├── KeInitializeEvent
│   ├── IoBuildSynchronousFsdRequest
│   │   ├── IoBuildAsynchronousFsdRequest
│   │   │   ├── IoAllocateIrp
│   │   │   ├── IoGetNextIrpStackLocation
│   │   │   ├── IoAllocateMdl [selon chemin]
│   │   │   └── MmProbeAndLockPages [selon chemin]
│   │   └── IopQueueThreadIrp
│   ├── IoCallDriver
│   └── KeWaitForSingleObject
├── HalpGetFullGeometry
│   └── IoBuildDeviceIoControlRequest
├── IoBuildSynchronousFsdRequest [IRP_MJ_READ]
├── IoCallDriver
├── KeWaitForSingleObject [si STATUS_PENDING]
├── HalpIsValidPartitionEntry
└── FstubFixupEfiPartition [selon type]

IoWritePartitionTable
├── HalExamineMBR
├── IoBuildSynchronousFsdRequest [READ ou WRITE]
├── IoCallDriver
├── KeWaitForSingleObject
└── HalpCalculateChsValues

IoSetPartitionInformation
├── HalExamineMBR
├── KeResetEvent
├── IoBuildSynchronousFsdRequest [READ ou WRITE]
├── IoCallDriver
└── KeWaitForSingleObject
```

### Graphe Graphviz — partitions, IRP et lettres

```dot
digraph nt_18_storage_partitions {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "IoInitSystem" -> "IopInitializeBootDrivers";
  "IoInitSystem" -> "IopInitializeSystemDrivers";
  "IoInitSystem" -> "IoAssignDriveLetters";
  "IoAssignDriveLetters" -> "HalpQueryDriveLayout";
  "IoAssignDriveLetters" -> "HalpQueryPartitionType";
  "IoAssignDriveLetters" -> "HalpSetMountLetter";
  "IoAssignDriveLetters" -> "IoCreateSymbolicLink";
  "HalpQueryDriveLayout" -> "IoBuildDeviceIoControlRequest" [label="DRIVE_LAYOUT"];
  "HalpQueryPartitionType" -> "IoBuildDeviceIoControlRequest" [label="PARTITION_INFO_EX"];
  "HalpSetMountLetter" -> "IoBuildDeviceIoControlRequest" [label="MOUNTMGR_CREATE_POINT"];
  "HalpSetMountLetter" -> "IoCallDriver";
  "HalpSetMountLetter" -> "KeWaitForSingleObject";
  "IoReadPartitionTable" -> "HalExamineMBR";
  "IoReadPartitionTable" -> "HalpGetFullGeometry";
  "IoReadPartitionTable" -> "HalpIsValidPartitionEntry";
  "IoReadPartitionTable" -> "FstubFixupEfiPartition";
  "IoReadPartitionTable" -> "IoBuildSynchronousFsdRequest";
  "IoReadPartitionTable" -> "IoCallDriver";
  "IoReadPartitionTable" -> "KeWaitForSingleObject";
  "HalExamineMBR" -> "KeInitializeEvent";
  "HalExamineMBR" -> "IoBuildSynchronousFsdRequest";
  "HalExamineMBR" -> "IoCallDriver";
  "HalExamineMBR" -> "KeWaitForSingleObject";
  "HalpGetFullGeometry" -> "IoBuildDeviceIoControlRequest";
  "IoWritePartitionTable" -> "IoBuildSynchronousFsdRequest";
  "IoWritePartitionTable" -> "IoCallDriver";
  "IoWritePartitionTable" -> "KeWaitForSingleObject";
  "IoWritePartitionTable" -> "HalpCalculateChsValues";
  "IoSetPartitionInformation" -> "IoBuildSynchronousFsdRequest";
  "IoSetPartitionInformation" -> "IoCallDriver";
  "IoSetPartitionInformation" -> "KeWaitForSingleObject";
  "IoBuildSynchronousFsdRequest" -> "IoBuildAsynchronousFsdRequest";
  "IoBuildSynchronousFsdRequest" -> "IopQueueThreadIrp";
  "IoBuildAsynchronousFsdRequest" -> "IoAllocateIrp";
  "IoBuildAsynchronousFsdRequest" -> "IoAllocateMdl";
  "IoBuildAsynchronousFsdRequest" -> "MmProbeAndLockPages";
  "IoBuildDeviceIoControlRequest" -> "IoAllocateIrp";
  "IoCallDriver" -> "IofCallDriver";
  "IofCallDriver" -> "IopfCallDriver";
  "IopfCallDriver" -> "Pilote disque ou MountMgr (externe)" [style=dashed, color="#2563EB", label="selon device cible"];
  "Pilote disque ou MountMgr (externe)" [fillcolor="#FFF7ED", color="#B45309"];
}
```

### 2. Montage des volumes : I/O Manager et RAW

Le montage associe un système de fichiers capable de reconnaître le contenu du volume à un périphérique réel. IopMountVolume construit une requête IRP_MJ_FILE_SYSTEM_CONTROL / IRP_MN_MOUNT_VOLUME pour un système de fichiers candidat, puis attend si nécessaire. Sur succès, IopMountInitializeVpb intervient dans l'initialisation du VPB. La liste de systèmes de fichiers enregistrés, les références des devices et la synchronisation du montage sont nécessaires pour éviter deux montages concurrents incohérents.

RAW est un système de fichiers minimal de secours ; il ne sait pas interpréter les répertoires et métadonnées NTFS/FAT. Le code raw/ est réellement disponible. RawInitialize crée des devices et enregistre le système de fichiers. RawFileSystemControl distribue entre montage, vérification et contrôle utilisateur. RawMountVolume crée un device de volume, initialise son VCB et associe le VPB. RawReadWriteDeviceControl peut transférer les requêtes vers le device cible après avoir installé une completion routine. L'accès brut est soumis aux droits et contrôles applicables : le fait qu'un volume ne soit pas reconnu ne permet pas de contourner ces contrôles.

### Arborescence C — montage et RAW

```text
RawInitialize
├── IoCreateDevice
├── IoRegisterShutdownNotification
└── IoRegisterFileSystem

IopMountVolume
├── KeWaitForSingleObject
├── ExAcquireResourceSharedLite
├── KeInitializeEvent
├── IoAllocateIrp
├── IoGetNextIrpStackLocation [IRP_MN_MOUNT_VOLUME]
├── IoCallDriver
│   └── Dispatch du FS candidat [indirect, exemple RAW]
│       └── RawDispatch
│           └── RawFileSystemControl
│               ├── RawMountVolume
│               │   ├── IoCreateDevice
│               │   ├── RawInitializeVcb
│               │   ├── IoCreateStreamFileObjectLite
│               │   └── FsRtlNotifyVolumeEvent
│               ├── RawVerifyVolume
│               ├── RawUserFsCtrl
│               └── RawCompleteRequest
├── IopMountInitializeVpb
└── KeSetEvent

RawDispatch
└── RawReadWriteDeviceControl
    ├── IoGetNextIrpStackLocation
    ├── IoSetCompletionRoutine [enregistrement]
    └── IoCallDriver [Vcb->TargetDeviceObject]
```

### Graphe Graphviz — montage et pile de volumes

```dot
digraph nt_18_storage_mount {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "RawInitialize" -> "IoCreateDevice";
  "RawInitialize" -> "IoRegisterFileSystem";
  "IopMountVolume" -> "ExAcquireResourceSharedLite";
  "IopMountVolume" -> "IoAllocateIrp";
  "IopMountVolume" -> "IoGetNextIrpStackLocation" [label="MOUNT_VOLUME"];
  "IopMountVolume" -> "IoCallDriver";
  "IopMountVolume" -> "KeWaitForSingleObject";
  "IopMountVolume" -> "IopMountInitializeVpb";
  "IopMountVolume" -> "KeSetEvent";
  "IoCallDriver" -> "Dispatch FS candidat" [style=dashed, color="#2563EB"];
  "Dispatch FS candidat" -> "NTFS / FAT (externe)" [style=dotted, color="#64748B"];
  "NTFS / FAT (externe)" [fillcolor="#FFF7ED", color="#B45309"];
  "Dispatch FS candidat" -> "RawDispatch" [style=dotted, color="#64748B", label="si RAW choisi"];
  "RawDispatch" -> "RawFileSystemControl";
  "RawFileSystemControl" -> "RawMountVolume";
  "RawFileSystemControl" -> "RawVerifyVolume";
  "RawFileSystemControl" -> "RawUserFsCtrl";
  "RawFileSystemControl" -> "RawCompleteRequest";
  "RawMountVolume" -> "IoCreateDevice";
  "RawMountVolume" -> "RawInitializeVcb";
  "RawMountVolume" -> "FsRtlNotifyVolumeEvent";
  "RawMountVolume" -> "VPB" [style=dotted, label="associe device de volume"];
  "RawDispatch" -> "RawReadWriteDeviceControl";
  "RawReadWriteDeviceControl" -> "IoSetCompletionRoutine";
  "RawReadWriteDeviceControl" -> "IoCallDriver" [label="TargetDeviceObject"];
  "IoCallDriver" -> "Pile volume / disque (externe)" [style=dashed, color="#2563EB", label="autre cible"];
  "Pile volume / disque (externe)" -> "Contrôleur / disque" [style=dotted];
}
```

### 3. Lecture de fichier : cache, défaut de page et requête disque

Une lecture peut être satisfaite par le cache sans accès matériel. Sur un chemin de lecture cachée, le FS externe peut appeler CcCopyRead ; une page non résidente peut nécessiter un défaut de page. MiDispatchFault possède une branche IoPageRead puis MiWaitForInPageComplete. IoPageRead construit une requête de pagination avec MDL, sélectionne le device associé au fichier et appelle IoCallDriver. Le FS et la pile de stockage traduisent ensuite le fichier ou le volume en commandes de blocs. Les chemins non cachés et certaines opérations de contrôle peuvent utiliser des IRP sans passer par CcCopyRead. Les pages à zéro et les pages en transition n'impliquent pas nécessairement d'I/O.

```text
NtReadFile
├── ObReferenceObjectByHandle
├── IoGetRelatedDeviceObject
├── IopAllocateIrp
├── IoAllocateMdl [selon chemin]
├── MmProbeAndLockPages [selon chemin]
└── IopSynchronousServiceTail
    ├── IoCallDriver
    └── KeWaitForSingleObject

FS externe, chemin caché [concept]
└── CcCopyRead
    ├── CcGetVirtualAddress
    ├── MmCheckCachedPageState
    └── RtlCopyBytes
        └── KiPageFault [exception possible, ASM]
            └── MmAccessFault
                └── MiDispatchFault
                    ├── IoPageRead
                    │   ├── IoGetRelatedDeviceObject
                    │   ├── IoAllocateIrp
                    │   ├── IoGetNextIrpStackLocation
                    │   └── IoCallDriver
                    └── MiWaitForInPageComplete
```

### 4. Écriture, cache et persistance

Une écriture cachée peut se terminer alors que les données résident seulement dans des pages sales. Le Cache Manager organise les écritures différées ; le Memory Manager gère également les pages modifiées des sections et du fichier d'échange. Ces mécanismes coopèrent avec les systèmes de fichiers pour la synchronisation. CcFlushCache appelle MmFlushSection dans certains chemins ; MmFlushSection appelle MiFlushSectionInternal, qui peut effectuer IoSynchronousPageWrite. Dans modwrite.c, MiModifiedPageWriter lance ou utilise des workers ; MiModifiedPageWriterWorker attend des événements et rassemble des pages modifiées ; MiMappedPageWriter appelle IoAsynchronousPageWrite avec MiWriteComplete comme callback de complétion sur le chemin observé.

La durabilité dépend également du système de fichiers, du cache matériel, des barrières/flush et du respect de ces commandes par le périphérique. Le journal de métadonnées NTFS protège la cohérence de ses structures, mais ne garantit pas que toutes les données utilisateur non flushées soient préservées en cas de panne. FlushFileBuffers, IRP_MJ_FLUSH_BUFFERS et les commandes de flush du stockage appartiennent à des couches distinctes ; le retour d'une écriture n'est pas automatiquement la preuve d'une persistance physique.

```text
NtWriteFile
└── IopSynchronousServiceTail
    └── IoCallDriver

CcFlushCache
└── MmFlushSection
    ├── FsRtlAcquireFileForCcFlushEx
    └── MiFlushSectionInternal
        └── IoSynchronousPageWrite
            ├── IoAllocateIrp
            └── IoCallDriver

MiModifiedPageWriter
├── PsCreateSystemThread
└── MiModifiedPageWriterWorker
    ├── KeWaitForMultipleObjects
    ├── MiGatherMappedPages
    └── MiGatherPagefilePages

MiMappedPageWriter [thread de fond]
├── KeWaitForSingleObject
├── FsRtlAcquireFileForModWriteEx
└── IoAsynchronousPageWrite
    └── MiWriteComplete [callback différé]
```

### Graphe Graphviz — cache, pagination et écritures

```dot
digraph nt_18_storage_cache {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "NtReadFile" -> "IopSynchronousServiceTail";
  "NtWriteFile" -> "IopSynchronousServiceTail";
  "IopSynchronousServiceTail" -> "IoCallDriver";
  "IopSynchronousServiceTail" -> "KeWaitForSingleObject";
  "IoCallDriver" -> "FS (externe)" [style=dashed, color="#2563EB", label="selon device"];
  "FS (externe)" [fillcolor="#FFF7ED", color="#B45309"];
  "FS (externe)" -> "CcCopyRead" [style=dotted, label="lecture cachée"];
  "FS (externe)" -> "CcCopyWrite" [style=dotted, label="écriture cachée"];
  "CcCopyRead" -> "CcGetVirtualAddress";
  "CcCopyRead" -> "RtlCopyBytes";
  "RtlCopyBytes" -> "KiPageFault" [style=dotted, label="si défaut"];
  "KiPageFault" -> "MmAccessFault" [color="#7C3AED", label="ASM"];
  "MmAccessFault" -> "MiDispatchFault";
  "MiDispatchFault" -> "IoPageRead";
  "MiDispatchFault" -> "MiWaitForInPageComplete";
  "IoPageRead" -> "IoAllocateIrp";
  "IoPageRead" -> "IoCallDriver";
  "CcCopyWrite" -> "Pages sales" [style=dotted, label="effet"];
  "Pages sales" -> "CcFlushCache" [style=dotted, label="flush éventuel"];
  "CcFlushCache" -> "MmFlushSection";
  "MmFlushSection" -> "MiFlushSectionInternal";
  "MiFlushSectionInternal" -> "IoSynchronousPageWrite";
  "IoSynchronousPageWrite" -> "IoCallDriver";
  "MiModifiedPageWriter" -> "MiModifiedPageWriterWorker";
  "MiModifiedPageWriterWorker" -> "MiGatherMappedPages";
  "MiModifiedPageWriterWorker" -> "MiGatherPagefilePages";
  "MiMappedPageWriter" -> "KeWaitForSingleObject";
  "MiMappedPageWriter" -> "FsRtlAcquireFileForModWriteEx";
  "MiMappedPageWriter" -> "IoAsynchronousPageWrite";
  "IoAsynchronousPageWrite" -> "MiWriteComplete" [style=dashed, color="#B45309", label="callback"];
  "IoCallDriver" -> "Pile stockage (externe)" [style=dashed, color="#2563EB", label="selon device"];
  "Pile stockage (externe)" -> "Disque / cache matériel" [style=dotted];
}
```

### 5. Événements disque : DMA, IRQ, DPC, IRP et réveil

Un pilote de classe peut exprimer une demande au port de stockage (par exemple à l'aide d'un SRB dans les piles SCSI historiques). Le port et le miniport programment le contrôleur, préparent les mappings DMA et maintiennent les requêtes actives. Les détails dépendent du matériel et ne figurent pas dans les sources du WRK. Un DMA transfère les données sans copie CPU octet par octet ; une MDL décrit les pages, mais n'est pas à elle seule une adresse utilisable par le périphérique.

Le disque peut compléter des commandes hors ordre. Un contrôleur signale éventuellement une IRQ ; le pilote traite l'ISR, peut planifier un DPC et terminer une ou plusieurs requêtes. Les callbacks de complétion remontent la pile. IopfCompleteRequest possède des branches qui signalent un événement ou mettent une APC en file ; IopCompleteRequest peut aussi signaler le FILE_OBJECT, un événement utilisateur ou insérer un paquet dans un IOCP. Le scénario de partitionnement de fstub utilise notamment des KEVENT locaux et attend en cas de STATUS_PENDING. L'IRP ne peut être considéré comme réussi qu'après inspection du statut et de la quantité transférée.

```text
Requête de stockage [pile externe]
└── DMA / contrôleur
    └── IRQ [transition matérielle]
        └── KiInterruptDispatch [ASM]
            └── ISR [callback]
                └── KeInsertQueueDpc [si nécessaire]

KiRetireDpcList [traitement différé]
└── Routine DPC [callback externe]
    └── IofCompleteRequest [si IRP terminé]
        └── pIofCompleteRequest [indirect]
            └── IopfCompleteRequest
                ├── CompletionRoutine [callback par couche]
                ├── KeSetEvent [branche directe]
                └── KeInsertQueueApc
                    └── IopCompleteRequest [APC différée, selon chemin]
                        ├── KeSetEvent
                        │   ├── KiWaitTestWithoutSideEffects
                        │   └── KiWaitTestSynchronizationObject
                        │       └── KiUnwaitThread
                        │           └── KiReadyThread
                        └── KeInsertQueue [IOCP si associé]

Thread demandeur
└── KeWaitForSingleObject
    ├── KiInsertOrSignalTimer [si attente temporisée]
    └── KiSwapThread [si attente]
```

### Graphe Graphviz — matériel et complétion

```dot
digraph nt_18_storage_completion {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  subgraph cluster_ext {
    label="Pile et matériel externes"; color="#B45309";
    node [fillcolor="#FFF7ED", color="#B45309"];
    "Classe / port / miniport" -> "Contrôleur / DMA" [style=dotted];
    "Contrôleur / DMA" -> "IRQ" [style=dashed, color="#B45309"];
  }
  "IoAllocateAdapterChannel" -> "HalAllocateAdapterChannel";
  "HalAllocateAdapterChannel" -> "Contrôleur / DMA" [style=dotted, label="ressources, pas transfert terminé"];
  "IRQ" -> "KiInterruptDispatch" [style=dotted, label="IDT / ASM"];
  "KiInterruptDispatch" -> "ISR" [style=dashed, color="#2563EB"];
  "ISR" -> "KeInsertQueueDpc" [style=dotted, label="si nécessaire"];
  "KeInsertQueueDpc" -> "KiRequestSoftwareInterrupt";
  "KiRequestSoftwareInterrupt" -> "KiRetireDpcList" [style=dashed, color="#B45309"];
  "KiRetireDpcList" -> "Routine DPC" [style=dashed, color="#2563EB"];
  "Routine DPC" -> "IofCompleteRequest" [style=dotted, label="si IRP terminé"];
  "IofCompleteRequest" -> "pIofCompleteRequest" [style=dashed, color="#2563EB"];
  "pIofCompleteRequest" -> "IopfCompleteRequest" [style=dashed, color="#2563EB"];
  "IopfCompleteRequest" -> "CompletionRoutine" [style=dashed, color="#2563EB"];
  "IopfCompleteRequest" -> "KeSetEvent";
  "IopfCompleteRequest" -> "KeInsertQueueApc";
  "KeInsertQueueApc" -> "IopCompleteRequest" [style=dashed, color="#B45309", label="APC différée"];
  "IopCompleteRequest" -> "KeSetEvent";
  "IopCompleteRequest" -> "KeInsertQueue" [label="IOCP selon branche"];
  "KeSetEvent" -> "KiWaitTestWithoutSideEffects";
  "KeSetEvent" -> "KiWaitTestSynchronizationObject";
  "KiWaitTestWithoutSideEffects" -> "KiUnwaitThread";
  "KiWaitTestSynchronizationObject" -> "KiUnwaitThread";
  "KiUnwaitThread" -> "KiReadyThread";
  "KiReadyThread" -> "KiInsertDeferredReadyList";
  "KeWaitForSingleObject" -> "KiSwapThread";
  "KiSwapThread" -> "Thread Waiting" [style=dotted];
  "KiInsertDeferredReadyList" -> "Thread Ready puis Running" [style=dashed, color="#B45309", label="scheduler"];
  "Thread Ready puis Running" -> "Vérifier IoStatus" [style=dotted];
}
```

### Scénario complet : lecture d'une partition

1. IoReadPartitionTable initialise un KEVENT et construit un IRP de lecture du secteur approprié.
2. IoCallDriver transmet l'IRP à la pile du disque. Si le statut immédiat est STATUS_PENDING, KeWaitForSingleObject peut suspendre le thread.
3. Le contrôleur effectue la lecture. Selon le matériel, une IRQ et un DPC permettent au pilote de traiter la fin de commande ; il complète l'IRP.
4. La complétion signale l'objet d'attente pertinent et publie le résultat. Le dispatcher rend le thread éligible ; le scheduler lui redonne éventuellement un CPU.
5. Le code inspecte IoStatus, les octets lus et la validité des structures avant d'interpréter les entrées de partition. Une erreur de lecture n'est pas une table vide.

### Invariants et exercices de lecture

- Respecter les bornes, l'alignement, la taille des secteurs, les offsets et l'ownership des buffers. Ne pas confondre succès d'envoi d'IRP et succès d'I/O.
- Un IRP est complété une seule fois ; une completion routine peut interrompre temporairement la remontée. Tenir compte des annulations, erreurs partielles, retrait de périphérique et délais.
- L'ordre de complétion de plusieurs I/O n'est pas nécessairement celui de leur soumission. Une notification n'est pas un flush de persistance.
- Les accès paginables et les attentes bloquantes doivent respecter l'IRQL ; ne pas bloquer dans l'ISR ou le DPC ordinaire.
- Dans drivesup.c, suivre HalExamineMBR et IoReadPartitionTable : calcul des offsets, allocation du buffer, signature, attente et traitement d'erreurs. Étudier IoWritePartitionTable uniquement par lecture ou sur une image disque de test jetable, jamais sur le disque système.
- Dans internal.c, relever l'IRP_MN_MOUNT_VOLUME, les candidats FS, les tests de retour et les transitions du VPB ; comparer avec RawMountVolume et RawReadWriteDeviceControl.
- Dans pagfault.c, suivre IoPageRead et l'attente de fin de pagination ; comparer avec CcFlushCache / MmFlushSection et le modified page writer. Ne pas confondre la mémoire virtuelle, le fichier d'échange et le stockage des fichiers.
- Dans iosubs.c, suivre les branches de complétion et l'initialisation des MDL ; dessiner séparément le thread demandeur et le contexte matériel.

```bash
cd WRK-v1.2/base/ntos
rg -n 'IoReadPartitionTable|HalExamineMBR|HalpQueryDriveLayout|IoAssignDriveLetters' fstub io
rg -n 'IopMountVolume|IRP_MN_MOUNT_VOLUME|RawMountVolume|RawReadWriteDeviceControl' io raw
rg -n 'IoPageRead|MiWaitForInPageComplete|IoSynchronousPageWrite|IoAsynchronousPageWrite' mm io
rg -n 'CcFlushCache|MmFlushSection|MiModifiedPageWriter|MiWriteComplete' cache mm
```

### Références externes (compléments)

- [Microsoft Learn — Storage Driver Architecture](https://learn.microsoft.com/en-us/windows-hardware/drivers/storage/storage-driver-architecture).
- [Microsoft Learn — Volume Parameter Block](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/wdm/ns-wdm-_vpb).
- [Microsoft Learn — I/O request packets](https://learn.microsoft.com/en-us/windows-hardware/drivers/gettingstarted/i-o-request-packets).

**Conclusion.** Le stockage est un excellent sujet pour relier Object Manager, I/O Manager, Cache Manager, Memory Manager, HAL et scheduler. Le WRK permet d'étudier les partitions historiques, le montage RAW et les chemins d'I/O jusqu'à la frontière des pilotes de stockage ; il ne contient pas l'implémentation des systèmes de fichiers NTFS/FAT ni celle des pilotes physiques. Les arborescences sélectionnent des appels observés et annotent les transitions externes/asynchrones, sans prétendre fournir une trace exhaustive ni une validation dynamique sur un disque réel.

---

<a id="19-smp"></a>

## SMP — Symmetric Multiprocessing : processeurs, IPI et cohérence

**Problème technique.** Comment faire tourner plusieurs threads simultanément sur des CPU partageant la mémoire sans corrompre les structures noyau ni utiliser des traductions mémoire obsolètes ?

SMP donne à plusieurs processeurs logiques la capacité d'exécuter le noyau. SMT partage les ressources d'un cœur physique ; NUMA introduit des coûts d'accès mémoire différents selon le nœud. NT 5.2 utilise des masques KAFFINITY de largeur dépendant de l'architecture, sans les processor groups modernes. Chaque CPU possède KPCR/KPRCB, son thread courant et idle, ses informations de planification. Une élévation d'IRQL limite certaines interruptions locales mais ne protège pas contre un autre CPU.

**Sources :** [ke/amd64/allproc.c](WRK-v1.2/base/ntos/ke/amd64/allproc.c) · [ke/amd64/initkr.c](WRK-v1.2/base/ntos/ke/amd64/initkr.c) · [ke/amd64/ipi.c](WRK-v1.2/base/ntos/ke/amd64/ipi.c) · [ke/amd64/intipi.asm](WRK-v1.2/base/ntos/ke/amd64/intipi.asm) · [ke/amd64/flushtb.c](WRK-v1.2/base/ntos/ke/amd64/flushtb.c) · [ke/xipi.c](WRK-v1.2/base/ntos/ke/xipi.c) · [ke/thredsup.c](WRK-v1.2/base/ntos/ke/thredsup.c) · [ke/amd64/ctxswap.asm](WRK-v1.2/base/ntos/ke/amd64/ctxswap.asm) · [ke/amd64/spinlock.c](WRK-v1.2/base/ntos/ke/amd64/spinlock.c) · [ke/ki.h](WRK-v1.2/base/ntos/ke/ki.h) · [inc/hal.h](WRK-v1.2/base/ntos/inc/hal.h) · [init/initos.c](WRK-v1.2/base/ntos/init/initos.c).

**Structures :** KPCR, KPRCB, KTHREAD, KPROCESS, KAFFINITY, KPROCESSOR_STATE, KSPIN_LOCK, KIPI_CONTEXT.

### 1. Démarrage et scheduler multiprocesseur

KeStartAllProcessors prépare notamment mémoire, descripteurs et piles des CPU secondaires, puis sollicite la HAL. Le détail matériel est externe au WRK. KiInitializeKernel initialise le contexte propre à chaque CPU. KiDeferredReadyThread prend en compte priorité, affinité et disponibilité des processeurs ; le thread Ready n'est pas forcément immédiatement Running. Le code acquiert les protections PRCB nécessaires et peut demander un dispatch distant.

```text
Phase1InitializationDiscard
└── KeStartAllProcessors
    ├── HalIsHyperThreadingEnabled
    ├── KiQueryProcessorNode
    ├── MmAllocateIndependentPages
    ├── KiCopyDescriptorMemory
    ├── KiSetDescriptorBase
    ├── MmCreateKernelStack
    └── HalStartNextProcessor [HAL externe]
CPU secondaire [transition matérielle]
└── KiInitializeKernel
    ├── KiSetCpuVendor
    ├── KiSetProcessorType
    ├── PoInitializePrcb
    └── KeInitializeThread

KiUnwaitThread
└── KiReadyThread
    └── KiInsertDeferredReadyList
        └── KiProcessDeferredReadyList [différé]
            └── KiDeferredReadyThread
                ├── KiAcquireThreadLock
                ├── KiComputeNewPriority
                ├── KeFindFirstSetLeftAffinity
                ├── KiAcquireTwoPrcbLocks
                ├── KiSendSoftwareInterrupt [distant]
                ├── KiReleaseTwoPrcbLocks
                └── KiRequestDispatchInterrupt [autre branche]
KiSwapThread
├── KiProcessDeferredReadyList
├── KiAcquirePrcbLock
├── KiSelectReadyThread
├── KiFindReadyThread
└── KiSwapContext [ASM]
```

```dot
digraph nt_19_smp_scheduler {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.35, ranksep=0.65];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "Phase1InitializationDiscard" -> "KeStartAllProcessors";
  "KeStartAllProcessors" -> "MmAllocateIndependentPages";
  "KeStartAllProcessors" -> "MmCreateKernelStack";
  "KeStartAllProcessors" -> "HalStartNextProcessor";
  "HalStartNextProcessor" -> "CPU secondaire" [style=dotted, color="#64748B", label="HAL externe"];
  "CPU secondaire" -> "KiInitializeKernel" [style=dotted, color="#64748B", label="entrée CPU"];
  "KiInitializeKernel" -> "PoInitializePrcb";
  "KiInitializeKernel" -> "KeInitializeThread";
  "KiUnwaitThread" -> "KiReadyThread";
  "KiReadyThread" -> "KiInsertDeferredReadyList";
  "KiInsertDeferredReadyList" -> "KiProcessDeferredReadyList" [style=dashed, color="#B45309"];
  "KiProcessDeferredReadyList" -> "KiDeferredReadyThread";
  "KiDeferredReadyThread" -> "KiComputeNewPriority";
  "KiDeferredReadyThread" -> "KiAcquireTwoPrcbLocks";
  "KiDeferredReadyThread" -> "KiSendSoftwareInterrupt";
  "KiDeferredReadyThread" -> "KiRequestDispatchInterrupt";
  "KiSendSoftwareInterrupt" -> "CPU distant" [style=dashed, color="#B45309", label="dispatch demandé"];
  "KiSwapThread" -> "KiSelectReadyThread";
  "KiSwapThread" -> "KiFindReadyThread";
  "KiSwapThread" -> "KiSwapContext" [color="#7C3AED"];
}
```


### 2. IPI : message entre processeurs

Une IPI est une interruption adressée à un ou plusieurs CPU, pas un KEVENT. Dans amd64/ipi.c, KiIpiSendRequest prépare les requêtes des CPU cibles, utilise notamment InterlockedExchangeAdd64 et appelle HalRequestIpi si TargetSet est non nul. KiIpiInterrupt (ASM) appelle KiIpiProcessRequests, qui traite les types de requête et peut invoquer RequestPacket->WorkerRoutine. KeIpiGenericCall coordonne un rendez-vous entre CPU à haut IRQL ; son callback ne doit ni bloquer ni accéder à du code paginable. Ce n'est pas un pool de workers.

```text
KeIpiGenericCall
├── KeAcquireSpinLockAtDpcLevel
├── KiIpiSendPacket
│   └── KiIpiSendRequest
│       ├── KeYieldProcessor
│       ├── InterlockedExchangeAdd64
│       └── HalRequestIpi
├── callback local [indirect]
├── KiIpiStallOnPacketTargets
└── KeReleaseSpinLockFromDpcLevel
CPU cible
└── KiIpiInterrupt [ASM]
    └── KiIpiProcessRequests
        ├── KiFlushSingleTb
        ├── KiFlushProcessTb
        └── RequestPacket->WorkerRoutine [indirect]
            └── KiIpiGenericCallTarget [cas générique]
                ├── InterlockedDecrement
                └── KiIpiSignalPacketDone
                    └── InterlockedXor64
```

```dot
digraph nt_19_smp_ipi {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.35, ranksep=0.65];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "KeIpiGenericCall" -> "KiIpiSendPacket";
  "KiIpiSendPacket" -> "KiIpiSendRequest";
  "KiIpiSendRequest" -> "InterlockedExchangeAdd64";
  "KiIpiSendRequest" -> "HalRequestIpi";
  "HalRequestIpi" -> "KiIpiInterrupt" [style=dashed, color="#B45309", label="CPU cible via matériel"];
  "KiIpiInterrupt" -> "KiIpiProcessRequests" [color="#7C3AED"];
  "KiIpiProcessRequests" -> "KiFlushSingleTb";
  "KiIpiProcessRequests" -> "KiFlushProcessTb";
  "KiIpiProcessRequests" -> "RequestPacket->WorkerRoutine" [style=dashed, color="#2563EB"];
  "RequestPacket->WorkerRoutine" -> "KiIpiGenericCallTarget" [style=dashed, color="#2563EB", label="cas générique"];
  "KiIpiGenericCallTarget" -> "InterlockedDecrement";
  "KiIpiGenericCallTarget" -> "KiIpiSignalPacketDone";
  "KiIpiSignalPacketDone" -> "InterlockedXor64";
  "KeIpiGenericCall" -> "KiIpiStallOnPacketTargets";
  "KiIpiSignalPacketDone" -> "KiIpiStallOnPacketTargets" [style=dotted, color="#64748B", label="fin observée"];
}
```


### 3. TLB shootdown et cohérence

Modifier une PTE en mémoire ne suffit pas à invalider une traduction cachée sur un autre CPU. La cohérence des caches de données n'est pas celle des TLB. Les fonctions de flushtb.c demandent selon le cas des invalidations distantes, effectuent le flush local et attendent une barrière avant la réutilisation sûre selon leur contrat. Les CPU visés dépendent du type de traduction ; pas nécessairement tous.

```text
KeFlushSingleTb / KeFlushMultipleTb
├── KeRaiseIrqlToSynchLevel
├── KeGetCurrentPrcb
├── KiIpiSendRequest
│   └── HalRequestIpi
├── KiFlushSingleTb [local]
├── KiIpiWaitForRequestBarrier
└── KeLowerIrql
KeFlushProcessTb
├── KiIpiSendRequest
├── KiFlushProcessTb
└── KiIpiWaitForRequestBarrier
CPU cible
└── KiIpiInterrupt
    └── KiIpiProcessRequests
        ├── KiFlushSingleTb
        ├── KiFlushProcessTb
        └── InterlockedExchangeAdd64
```

```dot
digraph nt_19_smp_tlb {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.35, ranksep=0.65];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "Modification PTE" -> "KeFlushSingleTb" [style=dotted, color="#64748B", label="besoin d'invalidation"];
  "KeFlushSingleTb" -> "KiIpiSendRequest";
  "KeFlushMultipleTb" -> "KiIpiSendRequest";
  "KeFlushProcessTb" -> "KiIpiSendRequest";
  "KeFlushSingleTb" -> "KiFlushSingleTb (local)";
  "KeFlushProcessTb" -> "KiFlushProcessTb (local)";
  "KiIpiSendRequest" -> "HalRequestIpi";
  "HalRequestIpi" -> "KiIpiInterrupt" [style=dashed, color="#B45309"];
  "KiIpiInterrupt" -> "KiIpiProcessRequests" [color="#7C3AED"];
  "KiIpiProcessRequests" -> "KiFlushSingleTb (distant)";
  "KiIpiProcessRequests" -> "KiFlushProcessTb (distant)";
  "KiIpiProcessRequests" -> "InterlockedExchangeAdd64";
  "KeFlushSingleTb" -> "KiIpiWaitForRequestBarrier";
  "KeFlushMultipleTb" -> "KiIpiWaitForRequestBarrier";
  "KeFlushProcessTb" -> "KiIpiWaitForRequestBarrier";
  "KiIpiProcessRequests" -> "KiIpiWaitForRequestBarrier" [style=dotted, color="#64748B", label="acquittement"];
  "KiIpiWaitForRequestBarrier" -> "Réutilisation sûre selon contrat" [style=dotted, color="#64748B"];
}
```


### 4. Invariants et exercices

- Spin lock : section courte, ordre global des verrous, pas d'attente bloquante. IRQL et exclusion inter-CPU sont deux concepts distincts.
- Interlocked* rend une opération atomique, pas tout un invariant à plusieurs champs. Respecter les barrières mémoire ; volatile ne remplace pas un verrou.
- Utiliser des structures par CPU si pertinent ; traiter migration, agrégation, localité NUMA et false sharing.
- Une ISR et des DPC sur différents CPU peuvent interagir avec des threads. Protéger les files, posséder la complétion d'un IRP une seule fois.
- Dans allproc.c, repérer la préparation du contexte secondaire ; dans thredsup.c, les masques d'affinité et les verrous PRCB.
- Dans ipi.c et intipi.asm, suivre la publication, la réception et l'acquittement d'une demande. Dans flushtb.c, comparer les trois fonctions de flush.
- En VM isolée 1, 2 et 4 vCPU, tester des compteurs concurrents et une file producteur/consommateur, vérifier les invariants et les erreurs. Aucun benchmark ni test dynamique n'a été effectué.

```bash
cd WRK-v1.2/base/ntos
rg -n 'KeStartAllProcessors|HalStartNextProcessor|KiInitializeKernel' ke init
rg -n 'KiIpiSendRequest|KiIpiProcessRequests|KeIpiGenericCall' ke
rg -n 'KeFlushSingleTb|KeFlushMultipleTb|KiIpiWaitForRequestBarrier' ke
rg -n 'KiDeferredReadyThread|KiAcquireTwoPrcbLocks|KiSendSoftwareInterrupt' ke
```


---

<a id="20-memory-map"></a>

## Memory Map — carte mémoire de la machine et espace d'adresses WRK

**Problème technique.** Comment le noyau découvre-t-il la RAM utilisable, évite-t-il les zones réservées et MMIO, puis construit-il ses espaces virtuels et les traductions que le processeur utilise ?

### 1. Trois cartes différentes

| Carte | Adresse | Propriétaire / usage |
|---|---|---|
| Physique système | Adresse physique CPU | RAM, trous, firmware, MMIO des périphériques |
| Virtuelle | Adresse du processus ou noyau | Images, piles, heaps, VAD, pools, cache, mappings |
| Bus / DMA | Adresse logique du périphérique | Traduction par plateforme/adaptateur, pas nécessairement identique à l'adresse physique CPU |

La RAM installée n'est pas forcément la RAM utilisable : le firmware et les périphériques réservent des plages. Au démarrage, le chargeur historique fournit au noyau LOADER_PARAMETER_BLOCK et MemoryDescriptorListHead. Les structures décrivent des plages de pages avec BasePage, PageCount et type mémoire ; le firmware/chargeur et leurs algorithmes de découverte ne sont pas inclus dans le WRK. Ne pas traiter une adresse physique quelconque comme de la RAM. Sur PC, les régions basses historiques, ROM et fenêtres PCI sont des exemples ; leurs bornes réelles dépendent du matériel et du firmware.

**Exemple pédagogique de carte physique (pas la carte réelle de ta machine) :**

| Plage physique | Usage possible |
|---|---|
| 0x00000000 – 0x0009FFFF | RAM basse, avec réservations possibles |
| 0x000A0000 – 0x000FFFFF | Zones historiques VGA/ROM/firmware, selon machine |
| À partir de 0x00100000 | RAM disponible et réservations selon descripteurs |
| Sous 4 Gio, plages variables | Fenêtres PCI MMIO et autres réservations |
| Au-dessus de 4 Gio | RAM remappée et/ou MMIO selon plateforme |

Les bornes sont illustratives, non universelles. Une machine de 8 Gio peut avoir de la RAM située au-dessus de l'adresse physique 8 Gio en raison des trous de décodage. La limite physique dépend du processeur et de la configuration.

### 2. Cartes virtuelles historiques x86 et amd64

Les deux tableaux suivants sont basés sur les commentaires des headers réellement présents dans le WRK : [mm/i386/mi386.h](WRK-v1.2/base/ntos/mm/i386/mi386.h) et [mm/amd64/miamd.h](WRK-v1.2/base/ntos/mm/amd64/miamd.h). Ils décrivent des layouts historiques, pas ceux de Windows 11 ; les tailles et frontières dynamiques peuvent varier, notamment /3GB, PAE et paramètres de boot sur x86. Une réservation virtuelle ne signifie pas que toute la région consomme de la RAM.

| x86 standard (extraits du layout) | Région |
|---|---|
| 0x00000000 – sous 0x80000000 | Espace utilisateur, zones interdites incluses |
| 0x80000000 | Début usuel noyau ; images chargées au boot |
| 0xC0000000 | Mapping des tables de pages (layout non-PAE illustré) |
| 0xC0400000 | Hyperspace |
| 0xC0C00000 | Structures de cache |
| 0xC1000000 | Cache système |
| 0xE1000000 | Début zone paged system dans le commentaire |
| 0xFFBE0000 | Zone crash dump |
| 0xFFC00000 | Réservation HAL de fin d'espace dans le commentaire |

| amd64 WRK (extraits du layout) | Région |
|---|---|
| 0x0000000000000000 | Début espace utilisateur (8 Tio historiques moins réservations) |
| 0x000007FFFFFEFFFF | MM_HIGHEST_USER_ADDRESS |
| 0x000007FFFFFF0000 | MM_USER_PROBE_ADDRESS / zone interdite 64 Kio |
| 0xFFFF080000000000 | MM_SYSTEM_RANGE_START |
| 0xFFFFF68000000000 | PTE_BASE, mapping des tables à quatre niveaux |
| 0xFFFFF70000000000 | Hyperspace |
| 0xFFFFF78000000000 | Shared system page |
| 0xFFFFF80000000000 | MM_KSEG0_BASE, mappings loader |
| 0xFFFFF90000000000 | Session space |
| 0xFFFFF98000000000 | Cache système |
| 0xFFFFFA8000000000 | Paged pool |
| 0xFFFFFAA000000000 | System PTE pool |
| 0xFFFFFAC000000000 | Nonpaged pool |
| 0xFFFFFFFF80000000 | Zone HAL réservée selon le commentaire |

Les adresses sont virtuelles. Le trou entre les parties basse et haute n'est pas un espace RAM continu. Le matériel amd64 historique utilise des adresses canoniques sur 48 bits ; le WRK ne rend pas toute la plage canonique accessible aux processus. x86 non-PAE utilise deux niveaux ; PAE utilise trois niveaux et des entrées adaptées. Les allocations réellement utilisées, le pool, les images et les mappings sont à observer sur le système démarré.

### 3. Initialiser la carte physique et virtuelle

**Sources :** [init/initos.c](WRK-v1.2/base/ntos/init/initos.c) · [mm/mminit.c](WRK-v1.2/base/ntos/mm/mminit.c) · [mm/amd64/initamd.c](WRK-v1.2/base/ntos/mm/amd64/initamd.c) · [mm/i386/init386.c](WRK-v1.2/base/ntos/mm/i386/init386.c) · [mm/amd64/miamd.h](WRK-v1.2/base/ntos/mm/amd64/miamd.h) · [mm/i386/mi386.h](WRK-v1.2/base/ntos/mm/i386/mi386.h) · [mm/iosup.c](WRK-v1.2/base/ntos/mm/iosup.c) · [mm/sysptes.c](WRK-v1.2/base/ntos/mm/sysptes.c) · [mm/mmfault.c](WRK-v1.2/base/ntos/mm/mmfault.c) · [mm/pagfault.c](WRK-v1.2/base/ntos/mm/pagfault.c) · [mm/amd64/flushtb.c](WRK-v1.2/base/ntos/mm/amd64/flushtb.c) · [inc/mm.h](WRK-v1.2/base/ntos/inc/mm.h).

Dans mminit.c, MmInitSystem initialise le MM par phases. Dans le chemin observé, MiInitMachineDependent(LoaderBlock) précède l'affectation de MmPhysicalMemoryBlock par MmInitializeMemoryLimits. Le commentaire de MiInitMachineDependent dans initamd.c précise la construction des tables, le mapping code/données/piles/traps, l'initialisation PFN et des listes libres. Les descripteurs empruntés pendant cette initialisation doivent être restaurés avant le calcul des runs physiques. PHYSICAL_MEMORY_DESCRIPTOR décrit des runs physiques gérés ; ce n'est pas une carte exhaustive des MMIO de la plateforme.

```text
ExpInitializeExecutive
└── MmInitSystem
    ├── MiInitializeIoTrackers
    ├── MiInitializeCacheOverrides
    ├── MiInitMachineDependent [initamd.c ou init386.c]
    │   └── Construction des tables et initialisation PFN [effets]
    ├── MmInitializeMemoryLimits
    │   └── MmPhysicalMemoryBlock [résultat, runs RAM]
    └── MiReportPhysicalMemory [selon architecture]
```

```dot
digraph nt_20_memorymap_boot {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.35, ranksep=0.65];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "Firmware / chargeur (externe)" -> "LOADER_PARAMETER_BLOCK" [style=dotted, color="#64748B"];
  "LOADER_PARAMETER_BLOCK" -> "MemoryDescriptorListHead" [style=dotted, color="#64748B", label="BasePage / PageCount / type"];
  "ExpInitializeExecutive" -> "MmInitSystem";
  "MmInitSystem" -> "MiInitializeIoTrackers";
  "MmInitSystem" -> "MiInitializeCacheOverrides";
  "MmInitSystem" -> "MiInitMachineDependent";
  "MemoryDescriptorListHead" -> "MiInitMachineDependent" [style=dotted, color="#64748B", label="données"];
  "MiInitMachineDependent" -> "Tables de pages" [style=dotted, color="#64748B"];
  "MiInitMachineDependent" -> "Base PFN / listes libres" [style=dotted, color="#64748B"];
  "MmInitSystem" -> "MmInitializeMemoryLimits";
  "MemoryDescriptorListHead" -> "MmInitializeMemoryLimits" [style=dotted, color="#64748B", label="données"];
  "MmInitializeMemoryLimits" -> "MmPhysicalMemoryBlock" [style=dotted, color="#64748B", label="runs physiques"];
  "MmInitSystem" -> "MiReportPhysicalMemory";
}
```


### 4. Traduire une adresse virtuelle en adresse physique

Pour une page 4 Kio amd64, décomposer VA en indices PXE (bits 47–39), PPE (38–30), PDE (29–21), PTE (20–12) et offset (11–0). Les niveaux correspondent à PML4, PDPT, PD et PT. CR3 sélectionne la racine ; les entrées portent adresse de page suivante et protections. Une grande page peut terminer le parcours plus haut. Une PTE présente pointe vers un PFN physique ; exemple fictif PFN 0x12345 et offset 0xABC donnent PA 0x12345ABC. Une PTE non présente peut contenir un état logiciel, pas une traduction valide. Un TLB évite certains parcours. Un défaut de page passe par KiPageFault → MmAccessFault ; les fonctions Mi* déterminent la résolution.

```dot
digraph nt_20_memorymap_translation {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.35, ranksep=0.65];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "VA canonique" -> "TLB" [style=dotted, color="#64748B", label="recherche"];
  "TLB" -> "PA + offset" [style=dotted, color="#64748B", label="hit"];
  "TLB" -> "CR3 / PXE" [style=dotted, color="#64748B", label="miss"];
  "CR3 / PXE" -> "PPE" [style=dotted, color="#64748B"];
  "PPE" -> "PDE" [style=dotted, color="#64748B"];
  "PDE" -> "PTE" [style=dotted, color="#64748B"];
  "PDE" -> "Grande page" [style=dotted, color="#64748B", label="si applicable"];
  "PTE" -> "PFN physique" [style=dotted, color="#64748B", label="si présente"];
  "PFN physique" -> "PA + offset" [style=dotted, color="#64748B"];
  "PTE" -> "KiPageFault" [style=dotted, color="#64748B", label="absence / protection"];
  "KiPageFault" -> "MmAccessFault" [color="#7C3AED"];
  "MmAccessFault" -> "MiDispatchFault";
  "MiDispatchFault" -> "MiResolveDemandZeroFault";
  "MiDispatchFault" -> "IoPageRead";
}
```


### 5. MMIO et périphérique PCI : relier la carte au projet Gaspard

Un BAR PCI décrit une ressource mémoire ou I/O. Le pilote de bus et PnP affectent/traduisent les ressources ; le driver de fonction reçoit les plages traduites. MmMapIoSpace crée un mapping virtuel noyau vers une plage physique I/O appropriée ; il n'alloue pas de RAM à l'adresse du BAR. Choisir le type de cache selon le contrat du matériel (éviter les alias de cache incompatibles). Respecter longueur, alignement, contrôles et durée de vie. Utiliser les primitives READ_REGISTER_* / WRITE_REGISTER_* ; ne pas déréférencer directement une adresse physique. Ne jamais exposer une interface qui mappe une adresse physique arbitraire fournie par l'utilisateur.

```text
MmMapIoSpace
├── MiMapWithLargePages [selon branche]
├── MiReserveSystemPtes
├── MiGetVirtualAddressMappedByPte
├── MiInsertIoSpaceMap
└── MiInsertPteTracker
MmUnmapIoSpace
├── MiRemovePteTracker
├── MiGetPteAddress
├── MiZeroMemoryPte
├── MiRemoveIoSpaceMap
├── MiReleaseSystemPtes
└── MiUnmapLargePages [selon branche]
```

```dot
digraph nt_20_memorymap_mmio {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.35, ranksep=0.65];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "BAR PCI" -> "Ressource traduite PnP" [style=dotted, color="#64748B"];
  "Ressource traduite PnP" -> "MmMapIoSpace" [style=dotted, color="#64748B", label="driver autorisé"];
  "MmMapIoSpace" -> "MiMapWithLargePages";
  "MmMapIoSpace" -> "MiReserveSystemPtes";
  "MmMapIoSpace" -> "MiInsertIoSpaceMap";
  "MmMapIoSpace" -> "MiGetVirtualAddressMappedByPte";
  "MiGetVirtualAddressMappedByPte" -> "VA noyau MMIO" [style=dotted, color="#64748B"];
  "VA noyau MMIO" -> "READ_REGISTER / WRITE_REGISTER" [style=dotted, color="#64748B"];
  "READ_REGISTER / WRITE_REGISTER" -> "Registres du périphérique" [style=dotted, color="#64748B"];
  "MmUnmapIoSpace" -> "MiZeroMemoryPte";
  "MmUnmapIoSpace" -> "MiRemoveIoSpaceMap";
  "MmUnmapIoSpace" -> "MiReleaseSystemPtes";
}
```


### 6. Exercices : observer la vraie carte d'une VM

- Lire les headers mi386.h et miamd.h puis relever les constantes et les commentaires. Comparer les layouts sans supposer que les zones virtuelles correspondent à une RAM contiguë.
- Avec WinDbg et symboles de la version cible, essayer !vm, !pte adresse, !pfn numéro, !process ; examiner les runs de nt!MmPhysicalMemoryBlock et les structures LOADER_PARAMETER_BLOCK quand accessibles au démarrage. Les commandes et symboles disponibles varient selon le débogueur et la version.
- Sous un Windows de test, consulter Informations système (msinfo32), Ressources matérielles → Mémoire ; comparer ressources PCI et quantité de RAM. Une carte mémoire exacte nécessite les données de la machine, que ce guide n'a pas collectées.
- Dans iosup.c, suivre l'allocation des PTE système et le type de cache ; dans flushtb.c, les invalidations SMP lors des changements de mappings. Ne pas lire/écrire des plages MMIO arbitraires pour tester.
- Comparer VAD (plages virtuelles), PTE (traduction), PFN (page physique) et MDL (description de pages pour I/O) : ces objets ne sont pas interchangeables.

---

<a id="21-mais-si-gaspard"></a>

## Mais si Gaspard ? — Construire nos propres composants NT-like

**Le défi :** et si on écrivait un périphérique PCI, un système de fichiers et un pilote disque pour comprendre NT en construisant ? Ce chapitre est un plan de conception, pas du code déjà ajouté. Les fonctions Gp* sont inventées pour nos futurs projets. Les graphes verts pointillés indiquent des appels ou relations **à implémenter**, les traits pleins des appels WRK vérifiés, les callbacks et transitions différées sont annotés.

### 0. Préparer le laboratoire

- Approche A : drivers WDM pour une VM NT 5.2 avec un DDK/WDK historique approprié ; étudier WRK comme référence. Le kit n'est pas un OS complet et n'inclut ni bus PCI, ni HAL complète, ni pilote port/disque.
- Approche B : OS personnel NT-like. Réimplémenter progressivement objets, handles, IRP, dispatch, locks, scheduler et PnP simplifié. Une ABI compatible avec Windows n'est pas acquise.
- VM isolée, snapshots, 1/2/4 vCPU, WinDbg et symboles correspondants, disque image de test séparé. Garder la VM historique hors Internet. Ne jamais tester le stockage expérimental sur un disque physique ou le disque de boot.
- Ordre conseillé : faux device RAM → IOCTL → file asynchrone → disque RAM → FS lecture seule → PCI émulé → miniport → intégration. Les trois projets peuvent être développés indépendamment.

### 1. Mais si Gaspard voulait ajouter un Device I/O PCI ?

**Objectif :** un périphérique PCI virtuel simple, BAR MMIO, commande et interruption ; application de test qui communique via DeviceIoControl.

1. Définir matériel fictif : Vendor/Device ID de laboratoire, BAR MMIO, registres ID/STATUS/COMMAND/IRQ_STATUS/IRQ_ACK, tailles, transitions, reset. Implémenter le modèle dans un émulateur comme QEMU ou choisir un device de test documenté. Le modèle matériel est un projet externe.
2. DriverEntry initialise DRIVER_OBJECT, enregistre MajorFunction (CREATE/CLOSE/CLEANUP/DEVICE_CONTROL/PNP/POWER) et DriverExtension->AddDevice. GpPciAddDevice reçoit le PDO fourni par le bus, crée un FDO via IoCreateDevice et s'attache avec IoAttachDeviceToDeviceStack. Ne pas réécrire soi-même les BAR ou scanner arbitrairement le bus.
3. Sur IRP_MN_START_DEVICE, respecter la propagation PnP et la réussite du driver inférieur. Lire CM_RESOURCE_LIST traduit : mémoire, port, interruption. Mapper le BAR mémoire avec MmMapIoSpace ; pour I/O port, employer les primitives adaptées.
4. Enregistrer et activer une interface device PnP ; l'application énumère via SetupAPI et ouvre avec CreateFile. Définir IOCTL_GP_GET_ID, IOCTL_GP_SUBMIT et IOCTL_GP_GET_STATUS, commencer avec METHOD_BUFFERED ; valider accès, longueur, version et état. Pas d'adresse noyau arbitraire exposée.
5. Implémenter GET_ID puis une commande avec READ_REGISTER_* / WRITE_REGISTER_* selon spécification. Tester erreurs, reset, timeout.
6. Initialiser DPC et connecter interruption via IoConnectInterrupt, à partir des ressources traduites. GpPciIsr vérifie que l'IRQ appartient au device, acquitte suivant le contrat puis programme un DPC. GpPciDpc dépile les opérations terminées et complète les IRP. Pas d'attente bloquante à ISR/DPC.
7. Publier les requêtes après IoMarkIrpPending dans une file cancel-safe (IO_CSQ si disponible dans le DDK cible), ownership unique et protection SMP. Timeout, annulation et retrait convergent vers une seule complétion.
8. DMA plus tard : obtenir adaptateur DMA adapté, utiliser opérations DMA et adresses logiques, gérer map registers et scatter/gather si supportés. MDL n'est pas une adresse de bus. Libérer mappings après fin confirmée.
9. Stop/remove : bloquer nouvelles requêtes, arrêter matériel, désactiver interface, synchroniser ISR/DPC, drainer les IRP, déconnecter interruption, unmap, détacher et supprimer le FDO selon PnP. Distinguer surprise removal et stop, employer remove locks.
10. Tester ID, commande, concurrence sur 1/2/4 CPU, erreur, annulation, retrait et absence de double completion. Critère : aucun accès MMIO après retrait.

| Structure future | Champs |
|---|---|
| GP_PCI_EXTENSION | FDO, lower device, PnP state, BAR/longueur, ISR/DPC, remove lock, file, spin lock |
| GP_REQUEST | IRP, état, identifiant, résultat, délai, références |
| GP_IOCTL_HEADER | version, taille, opcode |

```text
DriverEntry [futur]
└── enregistre GpPciAddDevice et dispatch
GpPciAddDevice
├── IoCreateDevice
├── IoAttachDeviceToDeviceStack
└── IoRegisterDeviceInterface
GpPciStartDevice
├── GpPciParseResources
├── MmMapIoSpace
├── IoConnectInterrupt
│   ├── KeInitializeInterrupt
│   └── KeConnectInterrupt
└── IoSetDeviceInterfaceState
GpPciDeviceControl
├── GpValidateRequest
├── GpQueueRequest
└── GpProgramRegisters
GpPciIsr → KeInsertQueueDpc
GpPciDpc
├── GpClaimCompletedRequest
└── IoCompleteRequest
GpPciRemoveDevice
├── GpDrainRequests
├── IoDisconnectInterrupt
├── MmUnmapIoSpace
├── IoDetachDevice
└── IoDeleteDevice
```

```dot
digraph nt_21_lab_pci {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.35, ranksep=0.65];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "DriverEntry (futur)" -> "GpPciAddDevice" [style=dotted, color="#059669", label="callback enregistré"];
  "GpPciAddDevice" -> "IoCreateDevice" [style=dotted, color="#059669"];
  "GpPciAddDevice" -> "IoAttachDeviceToDeviceStack" [style=dotted, color="#059669"];
  "GpPciStartDevice" -> "MmMapIoSpace" [style=dotted, color="#059669"];
  "GpPciStartDevice" -> "IoConnectInterrupt" [style=dotted, color="#059669"];
  "IoConnectInterrupt" -> "KeInitializeInterrupt";
  "IoConnectInterrupt" -> "KeConnectInterrupt";
  "MmMapIoSpace" -> "MiReserveSystemPtes";
  "GpPciDeviceControl" -> "GpValidateRequest" [style=dotted, color="#059669"];
  "GpPciDeviceControl" -> "GpQueueRequest" [style=dotted, color="#059669"];
  "GpPciDeviceControl" -> "GpProgramRegisters" [style=dotted, color="#059669"];
  "GpProgramRegisters" -> "BAR MMIO" [style=dotted, color="#059669"];
  "BAR MMIO" -> "GpPciIsr" [style=dashed, color="#B45309", label="IRQ"];
  "GpPciIsr" -> "KeInsertQueueDpc" [style=dotted, color="#059669"];
  "KeInsertQueueDpc" -> "GpPciDpc" [style=dashed, color="#B45309", label="callback"];
  "GpPciDpc" -> "GpClaimCompletedRequest" [style=dotted, color="#059669"];
  "GpPciDpc" -> "IoCompleteRequest" [style=dotted, color="#059669"];
  "GpPciRemoveDevice" -> "IoDisconnectInterrupt" [style=dotted, color="#059669"];
  "GpPciRemoveDevice" -> "MmUnmapIoSpace" [style=dotted, color="#059669"];
}
```


**Sources WRK :** [io/iomgr/iosubs.c](WRK-v1.2/base/ntos/io/iomgr/iosubs.c) · [mm/iosup.c](WRK-v1.2/base/ntos/mm/iosup.c) · [ke/amd64/intobj.c](WRK-v1.2/base/ntos/ke/amd64/intobj.c) · [ke/dpcobj.c](WRK-v1.2/base/ntos/ke/dpcobj.c) · [ke/dpcsup.c](WRK-v1.2/base/ntos/ke/dpcsup.c) · [inc/hal.h](WRK-v1.2/base/ntos/inc/hal.h). IoConnectInterrupt, IoDisconnectInterrupt, MmMapIoSpace et IoAttachDeviceToDeviceStack sont visibles ; le pilote PCI et le bus sont externes.

### 2. Mais si Gaspard voulait créer son propre File System ?

**Objectif :** GaspardFS, petit FS sur volume de test. Lire avant d'écrire, sans cache au début.

1. Définir format disque : superbloc (magic/version/bloc/bornes), bitmap d'allocation, table d'inodes ou enregistrements, répertoire racine, extents. Définir endianness, tailles, checksum éventuel et contrôles d'overflow. Ne pas écrire des structures C dépendant de padding.
2. Écrire un mkfs.gpfs et un inspecteur user mode sur fichier image jetable. Générer deux fichiers connus, tester images tronquées, offsets hors limites, doublons et tailles invalides.
3. Prototyper un FS en mémoire si utile : ouvrir, lire, lister, fermer. Distinguer CLEANUP (fin d'usage du handle) et CLOSE (fin de vie du FILE_OBJECT).
4. Enregistrer le FSD : device de contrôle FILE_DEVICE_DISK_FILE_SYSTEM, IoRegisterFileSystem, dispatch FILE_SYSTEM_CONTROL/MOUNT_VOLUME, CREATE/CLEANUP/CLOSE/READ/QUERY_INFORMATION/DIRECTORY_CONTROL/QUERY_VOLUME_INFORMATION. Renvoyer un statut explicite pour fonctions non supportées.
5. GpFsMountVolume lit le superbloc du device cible, valide magic/version et toutes les plages. STATUS_UNRECOGNIZED_VOLUME si format inconnu ; distinguer erreur de lecture. Créer device de volume, initialiser VCB et associer VPB selon protocole ; gérer références et rollback.
6. Définir VCB (volume), FCB (état partagé d'un fichier), CCB (ouverture). FILE_OBJECT->FsContext/FsContext2 peuvent référencer FCB/CCB. GpFsCreate résout chemin, accès et partage ; GpFsRead traduit offset logique → extent → offset de volume, limite à EOF.
7. I/O inférieure : IoBuildSynchronousFsdRequest + IoCallDriver + wait si pending en contexte autorisé. Vérifier IoStatus.Status/Information. Pas de récursion dans sa propre pile ; respecter alignement et buffers, gérer lecture partielle.
8. Écriture ensuite : bitmap, allocation, croissance, directory entries, synchronisation, erreurs partielles. Concevoir ordre d'écriture et récupération avant persistance ; commencer avec écrivain unique.
9. Cache et sections (avancé) : étudier FsRtl, CcInitializeCacheMap, CcCopyRead/Write, CcFlushCache, SECTION_OBJECT_POINTERS, callbacks de flush, paging I/O. Ne pas activer les mappings avant de maîtriser durée de vie et cohérence ; éviter deadlocks page fault/writeback.
10. Démontage : empêcher nouveau travail, drainer les I/O, traiter fichiers/sections actifs, flush et libérer références. Ajouter fsck de laboratoire, injection de corruption et panne simulée. Tester uniquement une image jetable.

| Structure future | Responsabilité |
|---|---|
| GP_SUPERBLOCK | Format, version, block size, régions |
| GP_VCB | Device inférieur, VPB, superbloc, locks, état |
| GP_FCB | Identité, extents, taille, références |
| GP_CCB | Contexte d'ouverture et énumération |

```text
GpFsDriverEntry
├── IoCreateDevice
└── IoRegisterFileSystem
GpFsFileSystemControl
└── GpFsMountVolume
    ├── GpReadSuperblock
    │   └── GpReadBlocks
    │       ├── IoBuildSynchronousFsdRequest
    │       ├── IoCallDriver
    │       └── KeWaitForSingleObject
    ├── GpValidateSuperblock
    ├── IoCreateDevice
    └── GpInitializeVcb
GpFsCreate
├── GpLookupPath
├── GpAcquireFcb
└── GpCreateCcb
GpFsRead
├── GpValidateRange
├── GpMapFileOffset
├── GpReadBlocks
└── IoCompleteRequest
GpFsWrite [phase 2]
├── GpAllocateBlocks
├── GpWriteBlocks
└── GpCommitMetadata
GpFsCachedRead [phase 3] → CcCopyRead
```

```dot
digraph nt_21_lab_fs {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.35, ranksep=0.65];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "GpFsDriverEntry" -> "IoRegisterFileSystem" [style=dotted, color="#059669"];
  "IopMountVolume" -> "GpFsMountVolume" [style=dashed, color="#2563EB", label="dispatch futur"];
  "GpFsMountVolume" -> "GpReadSuperblock" [style=dotted, color="#059669"];
  "GpFsMountVolume" -> "GpValidateSuperblock" [style=dotted, color="#059669"];
  "GpFsMountVolume" -> "IoCreateDevice" [style=dotted, color="#059669"];
  "GpFsMountVolume" -> "GpInitializeVcb" [style=dotted, color="#059669"];
  "GpReadSuperblock" -> "GpReadBlocks" [style=dotted, color="#059669"];
  "GpFsCreate" -> "GpLookupPath" [style=dotted, color="#059669"];
  "GpFsCreate" -> "GpAcquireFcb" [style=dotted, color="#059669"];
  "GpFsCreate" -> "GpCreateCcb" [style=dotted, color="#059669"];
  "GpFsRead" -> "GpMapFileOffset" [style=dotted, color="#059669"];
  "GpFsRead" -> "GpReadBlocks" [style=dotted, color="#059669"];
  "GpReadBlocks" -> "IoBuildSynchronousFsdRequest" [style=dotted, color="#059669"];
  "GpReadBlocks" -> "IoCallDriver" [style=dotted, color="#059669"];
  "GpReadBlocks" -> "KeWaitForSingleObject" [style=dotted, color="#059669"];
  "IoBuildSynchronousFsdRequest" -> "IoBuildAsynchronousFsdRequest";
  "IoCallDriver" -> "IofCallDriver";
  "GpFsRead" -> "IoCompleteRequest" [style=dotted, color="#059669"];
  "GpFsWrite" -> "GpAllocateBlocks" [style=dotted, color="#059669"];
  "GpFsWrite" -> "GpCommitMetadata" [style=dotted, color="#059669"];
  "IofCallDriver" -> "Volume inférieur" [style=dashed, color="#2563EB"];
}
```


**Sources WRK :** [raw/rawinit.c](WRK-v1.2/base/ntos/raw/rawinit.c) · [raw/fsctrl.c](WRK-v1.2/base/ntos/raw/fsctrl.c) · [raw/readwrit.c](WRK-v1.2/base/ntos/raw/readwrit.c) · [raw/rawdisp.c](WRK-v1.2/base/ntos/raw/rawdisp.c) · [io/iomgr/internal.c](WRK-v1.2/base/ntos/io/iomgr/internal.c) · [fstub/drivesup.c](WRK-v1.2/base/ntos/fstub/drivesup.c) · [cache/copysup.c](WRK-v1.2/base/ntos/cache/copysup.c) · [cache/cachesub.c](WRK-v1.2/base/ntos/cache/cachesub.c). RAW montre montage/dispatch, mais n'est pas un FS complet de type NTFS.

### 3. Mais si Gaspard voulait ajouter un pilote pour parler à des disques ?

**Objectif :** commencer par GaspardDisk, device bloc en RAM, avant de gérer une pile classe/port/miniport et un contrôleur PCI virtuel.

#### Niveau A — disque RAM

1. Définir ReadBlocks(LBA,count,buffer), WriteBlocks, Flush et GetGeometry. Taille de secteur de test (512 octets par exemple), capacité bornée, contrôles d'overflow et alignement. Tester LBA hors limites et requêtes nulles.
2. Créer un device FILE_DEVICE_DISK de laboratoire, dispatch CREATE/CLOSE/READ/WRITE/DEVICE_CONTROL/FLUSH_BUFFERS. Choisir contrat de buffers (direct I/O pour read/write, buffered IOCTL pour petits paramètres). Un device bloc nommé n'apparaît pas automatiquement dans Disk Management.
3. Backend RAM borné : GpDiskRead/Write valident ByteOffset et Length, mappent la MDL avec MmGetSystemAddressForMdlSafe si direct I/O, effectuent la copie, publient status/Information et complètent une seule fois.
4. Implémenter les IOCTL documentés adaptés (géométrie, longueur). L'intégration standard nécessite les contrats de stockage/PnP/identité, partition manager et mount manager ; les IOCTL seuls ne suffisent pas.
5. Introduire délai simulé via worker ou timer/DPC selon contexte, file cancel-safe, timeout et arrêt. Tester concurrence, erreur, annulation et retrait.
6. Brancher GaspardFS sur ce backend via lien explicite de labo ou pile volume correctement implémentée. Commencer par image préformatée, puis écrire et rouvrir.

#### Niveau B — pilote pour contrôleur réel ou émulé

1. Choisir modèle supporté par NT 5.2 et DDK cible : SCSIport ou Storport si disponible. Classe → port → miniport ; ne pas confondre driver de volume et miniport.
2. Étudier SCSI_REQUEST_BLOCK, CDB, statuts, sense data, identité/capacité/média, READ/WRITE/FLUSH. Les callbacks exacts (HwFindAdapter, HwInitialize, HwStartIo, notification de fin par exemple pour SCSIport) dépendent du port et doivent être validés dans son DDK.
3. Définir un contrôleur émulé documenté. Le miniport traduit les requêtes du port en commandes contrôleur, prépare DMA, publie la demande, traite la fin par IRQ et notifie le port. Le port/classe complète l'IRP ; le miniport ne contourne pas cette couche pour compléter l'IRP de classe.
4. Gérer profondeur de file, ownership, reset, timeout, retries bornés, erreurs et retrait. Respecter les API DMA, IRQL et contrats du port. Ne pas manipuler arbitrairement les ports physiques.
5. Intégrer le modèle PCI du premier projet comme contrôleur de blocs fictif avec READ/WRITE/FLUSH et descripteurs bornés. Valider identification et lecture non destructive, puis écriture sur image jetable. Réutiliser GaspardFS sur un volume de test.

```text
GpDiskDriverEntry
├── IoCreateDevice
└── enregistre les dispatch
GpDiskRead / GpDiskWrite
├── GpValidateBlockRange
├── MmGetSystemAddressForMdlSafe [direct I/O]
├── GpRamRead / GpRamWrite
└── IoCompleteRequest
GpDiskIoctl
├── GpQueryGeometry
└── GpQueryLength
GpDiskFlush → GpBackendFlush [RAM non persistante]

GpMiniportStartIo [callback du port, projet séparé]
├── GpTranslateStorageRequest
├── GpPrepareDma
└── GpSubmitControllerCommand
GpMiniportInterrupt / traitement différé
├── GpReadControllerStatus
├── GpReleaseDma
└── Notification de fin au port
    └── Complétion IRP par pile classe/port
```

```dot
digraph nt_21_lab_disk {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.35, ranksep=0.65];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "GpDiskRead" -> "GpValidateBlockRange" [style=dotted, color="#059669"];
  "GpDiskRead" -> "MmGetSystemAddressForMdlSafe" [style=dotted, color="#059669"];
  "GpDiskRead" -> "GpRamRead" [style=dotted, color="#059669"];
  "GpDiskRead" -> "IoCompleteRequest" [style=dotted, color="#059669"];
  "GpDiskWrite" -> "GpRamWrite" [style=dotted, color="#059669"];
  "GpDiskIoctl" -> "GpQueryGeometry" [style=dotted, color="#059669"];
  "GpDiskIoctl" -> "GpQueryLength" [style=dotted, color="#059669"];
  "GpFsRead" -> "GpDiskRead" [style=dotted, color="#059669", label="via pile bloc"];
  "Classe / port" -> "GpMiniportStartIo" [style=dashed, color="#2563EB", label="callback futur"];
  "GpMiniportStartIo" -> "GpPrepareDma" [style=dotted, color="#059669"];
  "GpMiniportStartIo" -> "GpSubmitControllerCommand" [style=dotted, color="#059669"];
  "GpSubmitControllerCommand" -> "Contrôleur PCI virtuel" [style=dotted, color="#059669"];
  "Contrôleur PCI virtuel" -> "GpMiniportInterrupt" [style=dashed, color="#B45309", label="IRQ"];
  "GpMiniportInterrupt" -> "Notification au port" [style=dotted, color="#059669"];
  "Notification au port" -> "Complétion IRP de classe" [style=dashed, color="#B45309"];
  "Complétion IRP de classe" -> "IofCompleteRequest" [style=dotted, color="#64748B"];
  "IofCompleteRequest" -> "pIofCompleteRequest" [style=dashed, color="#2563EB"];
  "pIofCompleteRequest" -> "IopfCompleteRequest" [style=dashed, color="#2563EB"];
}
```


### 4. Plan de réalisation et critères de réussite

| Jalon | Livrable | Test de réussite |
|---|---|---|
| 1 | GaspardTool + driver simple | GET_ID et erreurs de tailles correctement gérées |
| 2 | File asynchrone | 1000 requêtes, annulation, aucun double complete |
| 3 | GaspardDisk RAM | lecture/écriture bornées, géométrie, données identiques |
| 4 | mkfs + GaspardFS RO | lire deux fichiers d'une image, refuser une image invalide |
| 5 | Device PCI virtuel | BAR mappé, IRQ/DPC, start/stop/remove |
| 6 | Contrôleur bloc + miniport | lecture d'une image via la pile choisie |
| 7 | FS écriture + flush | tests coupure simulée, récupération et fsck |
| 8 | SMP | mêmes résultats à 1/2/4 vCPU, stress et teardown |

Les projets pourront un jour être organisés sous labs/gaspard/{pci,disk,fs,tools,tests} ; aucun de ces drivers ni dossier de code n'a été créé ici. Pour un OS personnel, implémenter d'abord les services qui apparaissent dans ces arborescences : handles, allocation, MMIO, IRQ/DPC, IRP, synchronisation et scheduler, puis le modèle de bus/volume. Les exemples sont des plans, non des drivers compilables ni une garantie de compatibilité. Les tests restent à réaliser.

**Références :** [Microsoft Learn — WDM](https://learn.microsoft.com/en-us/windows-hardware/drivers/kernel/introduction-to-wdm), [Storage Driver Architecture](https://learn.microsoft.com/en-us/windows-hardware/drivers/storage/storage-driver-architecture), [File System Drivers](https://learn.microsoft.com/en-us/windows-hardware/drivers/ifs/). Ces documents peuvent décrire des générations plus récentes ; utiliser les contrats du DDK de la cible.

---

<a id="14-transversal"></a>

## 21. Scénario transversal : IRQ → I/O → événement → scheduler

Cas pédagogique : lecture non satisfaite immédiatement, pilote matériel qui termine la requête après une interruption. Le driver et le matériel sont extérieurs au WRK. On distingue les deux flux suivants.

1. T1 (PASSIVE_LEVEL en général) soumet une lecture. Si le chemin synchrone attend et que la condition n'est pas satisfaite, il devient Waiting.
2. Le périphérique signale une IRQ ; l'ISR (DIRQL) peut programmer un DPC puis revenir.
3. Le DPC (DISPATCH_LEVEL en général) peut compléter l'IRP ; l'I/O Manager déroule la pile, éventuellement met en file un APC de complétion.
4. Selon le type d'I/O, la complétion signale un objet approprié, met à jour le résultat ou notifie une autre forme de complétion. Le wait doit porter sur l'objet effectivement signalé : un UserEvent, un événement de FILE_OBJECT ou un autre objet selon le chemin.
5. Le dispatcher rend T1 Ready ; le scheduler choisit quand il devient Running. T1 vérifie le résultat, puis le service retourne. Un chemin avec APC de complétion ne doit pas être assimilé au chemin direct KeSetEvent.

```text
T1 : appel NtReadFile
└── NtReadFile [concept / à vérifier]
    └── IopSynchronousServiceTail
        ├── IoCallDriver
        │   └── IofCallDriver
        │       └── IopfCallDriver
        │           └── Dispatch du pilote [indirect : IRP]
        └── KeWaitForSingleObject
            └── KiSwapThread
                └── Thread T1 Waiting [concept / à vérifier : si attente non satisfaite]
IRQ matériel
└── KiInterruptDispatch [concept / à vérifier : via IDT]
    └── ISR du pilote [indirect]
        └── KeInsertQueueDpc [concept / à vérifier]
            └── KiRequestSoftwareInterrupt
                └── KiRetireDpcList [asynchrone]
                    └── Routine DPC [indirect]
                        └── IofCompleteRequest [concept / à vérifier]
                            └── pIofCompleteRequest [indirect]
                                └── IopfCompleteRequest [indirect]
                                    ├── KeSetEvent
                                    │   ├── KiWaitTestWithoutSideEffects
                                    │   │   └── KiUnwaitThread
                                    │   │       └── KiReadyThread
                                    │   │           └── KiInsertDeferredReadyList
                                    │   │               └── KiProcessDeferredReadyList [asynchrone]
                                    │   │                   └── KiDeferredReadyThread
                                    │   │                       └── Thread T1 Ready [concept / à vérifier]
                                    │   │                           └── Thread T1 Running [concept / à vérifier : si sélectionné]
                                    │   │                               └── Retour de NtReadFile [concept / à vérifier : après traitement final]
                                    │   └── KiWaitTestSynchronizationObject
                                    │       └── KiUnwaitThread (voir ailleurs)
                                    └── KeInsertQueueApc
                                        └── IopCompleteRequest [asynchrone : APC selon le chemin]
```

```dot
digraph nt_14_transversal {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "T1 : appel NtReadFile" [fillcolor="#DBEAFE", penwidth=2];
  "IRQ matériel" [fillcolor="#DBEAFE", penwidth=2];
  "T1 : appel NtReadFile" -> "NtReadFile" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "NtReadFile" -> "IopSynchronousServiceTail";
  "IopSynchronousServiceTail" -> "IoCallDriver";
  "IoCallDriver" -> "IofCallDriver";
  "IofCallDriver" -> "IopfCallDriver";
  "IopfCallDriver" -> "Dispatch du pilote" [style=dashed, color="#2563EB", label="indirect : IRP"];
  "IopSynchronousServiceTail" -> "KeWaitForSingleObject";
  "KeWaitForSingleObject" -> "KiSwapThread";
  "KiSwapThread" -> "Thread T1 Waiting" [style=dotted, color="#64748B", label="concept / à vérifier : si attente non satisfaite"];
  "IRQ matériel" -> "KiInterruptDispatch" [style=dotted, color="#64748B", label="concept / à vérifier : via IDT"];
  "KiInterruptDispatch" -> "ISR du pilote" [style=dashed, color="#2563EB", label="indirect"];
  "ISR du pilote" -> "KeInsertQueueDpc" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "KeInsertQueueDpc" -> "KiRequestSoftwareInterrupt";
  "KiRequestSoftwareInterrupt" -> "KiRetireDpcList" [style=dashed, color="#B45309", label="asynchrone"];
  "KiRetireDpcList" -> "Routine DPC" [style=dashed, color="#2563EB", label="indirect"];
  "Routine DPC" -> "IofCompleteRequest" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "IofCompleteRequest" -> "pIofCompleteRequest" [style=dashed, color="#2563EB", label="indirect"];
  "pIofCompleteRequest" -> "IopfCompleteRequest" [style=dashed, color="#2563EB", label="indirect"];
  "IopfCompleteRequest" -> "KeSetEvent";
  "IopfCompleteRequest" -> "KeInsertQueueApc";
  "KeInsertQueueApc" -> "IopCompleteRequest" [style=dashed, color="#B45309", label="asynchrone : APC selon le chemin"];
  "KeSetEvent" -> "KiWaitTestWithoutSideEffects";
  "KeSetEvent" -> "KiWaitTestSynchronizationObject";
  "KiWaitTestWithoutSideEffects" -> "KiUnwaitThread";
  "KiWaitTestSynchronizationObject" -> "KiUnwaitThread";
  "KiUnwaitThread" -> "KiReadyThread";
  "KiReadyThread" -> "KiInsertDeferredReadyList";
  "KiInsertDeferredReadyList" -> "KiProcessDeferredReadyList" [style=dashed, color="#B45309", label="asynchrone"];
  "KiProcessDeferredReadyList" -> "KiDeferredReadyThread";
  "KiDeferredReadyThread" -> "Thread T1 Ready" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "Thread T1 Ready" -> "Thread T1 Running" [style=dotted, color="#64748B", label="concept / à vérifier : si sélectionné"];
  "Thread T1 Running" -> "Retour de NtReadFile" [style=dotted, color="#64748B", label="concept / à vérifier : après traitement final"];
}
```

### Différencier les mécanismes événementiels

| Mécanisme | Déclencheur | Contexte | Conséquence |
|---|---|---|---|
| KEVENT | KeSetEvent | IRQL permis par l'API | État signalé, satisfaction des waits |
| Mutex/mutant | KeReleaseMutant | Propriétaire / contexte valide | Ressource potentiellement acquise par un waiter |
| ISR | IRQ | DIRQL | Traitement matériel court |
| DPC | KeInsertQueueDpc / timer | DISPATCH_LEVEL ordinaire | Travail différé, pas de wait bloquant |
| APC | KeInsertQueueApc | Contexte d'un thread, selon type d'APC | Travail en contexte thread ; APC utilisateur si conditions réunies |
| Worker | ExQueueWorkItem | Thread système, PASSIVE_LEVEL | Travail pouvant nécessiter une attente |
| Timer | Échéance | Dispatcher / DPC selon usage | Signal d'objet timer, éventuellement callback |
| IRP completion | Pilote / I/O Manager | Selon chemin, jusqu'à DISPATCH_LEVEL pour IoCompleteRequest | Remontée callbacks, résultat, notification |
| Syscall | Instruction volontaire | Entrée noyau du thread | Exécution du service demandé |
| Page fault | Accès mémoire | Exception CPU | Résolution de page ou exception |

Les valeurs d'IRQL et contraintes exactes doivent être vérifiées pour chaque routine. Un event manual-reset conserve l'état ; un auto-reset consomme la notification sur une attente satisfaite ; un sémaphore peut compter des unités. Pour plusieurs producteurs et un consommateur, protéger la condition ou la file de travail en plus du signal, et retester la condition après réveil.

<a id="15-outils"></a>

## 22. Générer les SVG et approfondir

Les 33 graphes sont inclus au format Graphviz DOT dans ce fichier Markdown unique. GitHub affiche généralement le code DOT et non le rendu graphique. Pour produire tous les fichiers .dot et .svg localement, installer Graphviz (commande `dot`) et Python 3, puis exécuter depuis la racine du dépôt :

```bash
python3 - <<'PY'
from pathlib import Path
import re
import subprocess

source = Path("WINDOWS_NT_ARCHITECTURE.md").read_text(encoding="utf-8")
out = Path("graphviz")
out.mkdir(exist_ok=True)
for block in re.findall(r"```dot\n(.*?)\n```", source, re.S):
    name = re.search(r"^digraph\s+(\w+)", block).group(1)
    dot = out / (name + ".dot")
    svg = out / (name + ".svg")
    dot.write_text(block + "\n", encoding="utf-8")
    subprocess.run(["dot", "-Tsvg", str(dot), "-o", str(svg)], check=True)
    print(svg)
PY
```

Sous Windows, on peut enregistrer le contenu Python dans un fichier et utiliser `py script.py` dans PowerShell. Les fichiers graphiques générés ne sont pas ajoutés au dépôt par cette documentation.

### Navigation et extraction d'appels

```bash
cd WRK-v1.2/base/ntos
rg -n '^(NtSetEvent|KeSetEvent|KiUnwaitThread|KiReadyThread|KiDeferredReadyThread)\s*\(' .
rg -n 'KiWaitTestWithoutSideEffects|KiWaitTestSynchronizationObject' ke
rg -n 'KiSystemCall64|KiPageFault|KiInterruptDispatch' ke/amd64
rg -n 'IopfCallDriver|IopfCompleteRequest|IopCompleteRequest' .
rg -n 'SignalState|WaitListHead|WaitBlockList|DeferredReadyList' ke inc
```

Utiliser ripgrep (`rg`), Universal Ctags, cscope ou un indexeur C pour naviguer. Pour un graphe exhaustif, préparer une base de compilation correspondant à l'architecture et aux macros du build historique ; utiliser ensuite un analyseur C (par exemple Clang, CodeQL ou Doxygen/Graphviz selon les contraintes du vieux code). Un index textuel n'est pas un graphe d'appels fiable : macros, inline, pointeurs, callbacks et assembleur nécessitent résolution ou annotation manuelle. Les modules externes restent des feuilles. Éviter de mélanger les branches x86 et amd64 dans un graphe de configuration unique.

### Programme de lecture conseillé

| Étape | Lecture | Question de contrôle |
|---|---|---|
| 1 | Object Manager + événements | Comment un HANDLE devient-il un objet et comment le protéger ? |
| 2 | Wait + scheduler + mutex | Comment un thread se bloque-t-il et reprend-il ? |
| 3 | Syscall + sécurité | Comment une demande utilisateur est-elle autorisée ? |
| 4 | Memory Manager | Où une réservation devient-elle une page physique ? |
| 5 | Interruptions + I/O | Comment une requête asynchrone est-elle terminée ? |
| 6 | Cache Manager | Quel lien entre page fault, lecture de fichier et flush ? |
| 7 | Drivers et modèles | Comment les callbacks et la pile relient noyau et périphérique ? |
| 8 | Boot + contrat chargeur/noyau | Dans quel ordre les dépendances deviennent-elles disponibles et quelles données initiales le chargeur transmet-il ? |

### Références externes (compléments, pas preuves du code WRK)

- [Microsoft Learn — Overview of Windows components](https://learn.microsoft.com/en-us/windows-hardware/drivers/kernel/overview-of-windows-components)
- [Microsoft Learn — Introduction to kernel dispatcher objects](https://learn.microsoft.com/en-us/windows-hardware/drivers/kernel/introduction-to-kernel-dispatcher-objects)
- [Microsoft Learn — IRPs](https://learn.microsoft.com/en-us/windows-hardware/drivers/gettingstarted/i-o-request-packets)
- [Microsoft Learn — Windows Driver Frameworks](https://learn.microsoft.com/en-us/windows-hardware/drivers/wdf/)
- [Graphviz — langage DOT](https://graphviz.org/doc/info/lang.html)

Pour les détails historiques, privilégier aussi *Microsoft Windows Internals*, 4e édition (Russinovich et Solomon), cité dans le README. Les documents actuels peuvent décrire des versions postérieures au WRK.

**Limites :** documentation de parcours représentatifs ; pas de résolution exhaustive des pointeurs de fonction, ni d'expérimentation sur un noyau compilé. Les arêtes indirectes et conceptuelles sont des pistes à confirmer dans le build ou dans le pilote concerné.
