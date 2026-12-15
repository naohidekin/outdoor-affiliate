function compareVersions(local, remoteTimestamp) {
  const localTime = Date.parse(local?.updatedAt ?? "");
  const remoteTime = Date.parse(remoteTimestamp ?? "");
  if (Number.isFinite(localTime) && Number.isFinite(remoteTime)) {
    return Math.sign(localTime - remoteTime);
  }
  return null;
}

export function pullDetailIds(remoteIndex, local) {
  const byId = new Map(local.filter(item => item?.id).map(item => [item.id, item]));
  return remoteIndex.filter(row => {
    const compare = compareVersions(byId.get(row.id), row.updated_at);
    return compare === null || compare === -1;
  }).map(row => row.id);
}

export function mergeWithLocal(remote, local, syncedIds) {
  const localById = new Map(local.filter(item => item?.id).map(item => [item.id, item]));
  const synced = new Set(syncedIds || []);
  let keptModified = 0;
  const merged = remote.map(row => {
    const item = localById.get(row.id);
    if (compareVersions(item, row.updatedAt) === 1) {
      keptModified++;
      return item;
    }
    return row;
  });

  const remoteIds = new Set(remote.map(row => row.id));
  const pendingNew = local.filter(item =>
    item?.id && !remoteIds.has(item.id) && !synced.has(item.id)
  );
  return {
    merged: [...merged, ...pendingNew],
    kept: pendingNew.length + keptModified,
  };
}
