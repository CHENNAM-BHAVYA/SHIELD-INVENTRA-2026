(function () {
  "use strict";

  const DATABASE_NAME = "shield-offline-actions";
  const DATABASE_VERSION = 1;
  const STORE_NAME = "actions";
  let databasePromise;

  function unavailableError() {
    return new Error(
      "Private offline storage is unavailable or full. The SOS request was not queued.",
    );
  }

  function openDatabase() {
    if (!("indexedDB" in window)) return Promise.reject(unavailableError());
    if (databasePromise) return databasePromise;

    databasePromise = new Promise((resolve, reject) => {
      const request = window.indexedDB.open(DATABASE_NAME, DATABASE_VERSION);
      request.onupgradeneeded = () => {
        const database = request.result;
        if (!database.objectStoreNames.contains(STORE_NAME)) {
          const store = database.createObjectStore(STORE_NAME, { keyPath: "id" });
          store.createIndex("ownerId", "ownerId", { unique: false });
        }
      };
      request.onsuccess = () => {
        request.result.onversionchange = () => request.result.close();
        resolve(request.result);
      };
      request.onerror = () => reject(unavailableError());
      request.onblocked = () => reject(unavailableError());
    }).catch((error) => {
      databasePromise = null;
      throw error;
    });
    return databasePromise;
  }

  function transact(mode, operation) {
    return openDatabase().then((database) => new Promise((resolve, reject) => {
      let result;
      let failed = false;
      const transaction = database.transaction(STORE_NAME, mode);
      const fail = () => {
        if (failed) return;
        failed = true;
        reject(unavailableError());
      };
      transaction.oncomplete = () => {
        if (!failed) resolve(result);
      };
      transaction.onerror = fail;
      transaction.onabort = fail;
      try {
        operation(transaction.objectStore(STORE_NAME), (value) => {
          result = value;
        }, fail);
      } catch (error) {
        try { transaction.abort(); } catch (_) {}
        failed = true;
        reject(error);
      }
    }));
  }

  function list(ownerId) {
    return transact("readonly", (store, setResult) => {
      const request = store.index("ownerId").getAll(ownerId);
      request.onsuccess = () => setResult(
        request.result.sort((left, right) => right.createdAt - left.createdAt),
      );
    });
  }

  function resume(ownerId) {
    return transact("readwrite", (store, setResult) => {
      const request = store.index("ownerId").getAll(ownerId);
      request.onsuccess = () => {
        const items = request.result;
        items.forEach((item) => {
          if (item.status === "PENDING" && item.authRequired) {
            item.authRequired = false;
            item.nextAttemptAt = 0;
            store.put(item);
          }
        });
        setResult(items);
      };
    });
  }

  function enqueue(item) {
    return transact("readwrite", (store, setResult, fail) => {
      const request = store.add(item);
      request.onsuccess = () => setResult(item);
      request.onerror = (event) => {
        event.preventDefault();
        event.stopPropagation();
        fail();
      };
    });
  }

  function claim(id, ownerId, workerId, now, leaseMilliseconds) {
    return transact("readwrite", (store, setResult) => {
      const request = store.get(id);
      request.onsuccess = () => {
        const item = request.result;
        if (!item || item.ownerId !== ownerId || item.authRequired) return;
        const expiredLease = item.status === "SYNCING" &&
          Number(item.syncLeaseUntil) <= now;
        const eligibleStatus = item.status === "PENDING" || expiredLease;
        if (!eligibleStatus || Number(item.nextAttemptAt || 0) > now) return;
        item.status = "SYNCING";
        item.attemptCount = Number(item.attemptCount || 0) + 1;
        item.mayHaveReachedServer = true;
        item.lastAttemptAt = now;
        item.syncOwner = workerId;
        item.syncLeaseUntil = now + leaseMilliseconds;
        store.put(item);
        setResult(item);
      };
    });
  }

  function finish(id, ownerId, workerId, changes) {
    return transact("readwrite", (store, setResult) => {
      const request = store.get(id);
      request.onsuccess = () => {
        const item = request.result;
        if (
          !item ||
          item.ownerId !== ownerId ||
          item.status !== "SYNCING" ||
          item.syncOwner !== workerId
        ) {
          setResult(null);
          return;
        }
        Object.assign(item, changes);
        delete item.syncOwner;
        delete item.syncLeaseUntil;
        store.put(item);
        setResult(item);
      };
    });
  }

  function cancel(id, ownerId) {
    return transact("readwrite", (store, setResult) => {
      const request = store.get(id);
      request.onsuccess = () => {
        const item = request.result;
        if (
          !item ||
          item.ownerId !== ownerId ||
          !["PENDING", "FAILED"].includes(item.status)
        ) {
          setResult(null);
          return;
        }
        item.status = "CANCELLED";
        item.cancelledAt = Date.now();
        item.payload = null;
        item.errorCode = null;
        item.errorMessage = "Cancelled on this device; no further sync will be attempted.";
        item.authRequired = false;
        store.put(item);
        setResult(item);
      };
    });
  }

  function retry(id, ownerId) {
    return transact("readwrite", (store, setResult) => {
      const request = store.get(id);
      request.onsuccess = () => {
        const item = request.result;
        if (
          !item ||
          item.ownerId !== ownerId ||
          item.status !== "FAILED" ||
          !item.retryable
        ) {
          setResult(null);
          return;
        }
        item.status = "PENDING";
        item.attemptCount = 0;
        item.nextAttemptAt = 0;
        item.authRequired = false;
        item.errorCode = null;
        item.errorMessage = null;
        store.put(item);
        setResult(item);
      };
    });
  }

  window.ShieldOfflineQueue = {
    open: openDatabase,
    list,
    resume,
    enqueue,
    claim,
    finish,
    cancel,
    retry,
  };
})();
