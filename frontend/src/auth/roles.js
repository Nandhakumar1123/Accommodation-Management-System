export const USER_ROLES = {
  ADMIN: 'Admin',
  MANAGER: 'Accommodation Manager',
  RESIDENT: 'Resident',
}

export function dashboardPathForRole(role) {
  switch (role) {
    case USER_ROLES.ADMIN:
      return '/admin'
    case USER_ROLES.MANAGER:
      return '/manager'
    case USER_ROLES.RESIDENT:
      return '/resident'
    default:
      return '/login'
  }
}