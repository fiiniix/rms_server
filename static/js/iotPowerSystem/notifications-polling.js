/**
 * Notification polling system - Only connects to WebSocket when there are updates
 * Polls database every 30 seconds via HTTP API (not WebSocket)
 * Only connects WebSocket when unread notifications are detected
 */

class NotificationPoller {
    constructor(options = {}) {
        this.pollInterval = options.pollInterval || 30000; // 30 seconds default
        this.checkUrl = options.checkUrl || '/authentications/api/check-unread/';
        this.getUrl = options.getUrl || '/authentications/api/get-unread/';
        this.pollTimerId = null;
        this.socket = null;
        this.lastNotificationCount = 0;
        this.isConnecting = false;
    }

    /**
     * Start the polling system
     */
    start() {
        console.log('Starting notification polling system...');
        // Check immediately on start
        this.checkForUpdates();
        // Then set up periodic polling
        this.pollTimerId = setInterval(() => this.checkForUpdates(), this.pollInterval);
    }

    /**
     * Stop the polling system
     */
    stop() {
        console.log('Stopping notification polling system...');
        if (this.pollTimerId) {
            clearInterval(this.pollTimerId);
            this.pollTimerId = null;
        }
        if (this.socket) {
            this.socket.close();
            this.socket = null;
        }
    }

    /**
     * Check for unread notifications via HTTP API (lightweight polling)
     */
    async checkForUpdates() {
        try {
            const response = await fetch(this.checkUrl);
            if (!response.ok) {
                console.error('Failed to check notifications:', response.status);
                return;
            }

            const data = await response.json();
            const hasUnread = data.has_unread;
            const unreadCount = data.unread_count;

            // Only fetch full details if there are unread notifications
            if (hasUnread && unreadCount !== this.lastNotificationCount) {
                console.log(`Found ${unreadCount} unread notifications`);
                this.lastNotificationCount = unreadCount;
                await this.fetchAndDisplayNotifications();
            } else if (!hasUnread && this.lastNotificationCount > 0) {
                // Clear notifications if all have been read
                console.log('All notifications read, clearing display');
                this.lastNotificationCount = 0;
                this.clearNotificationDisplay();
            }
        } catch (error) {
            console.error('Error checking notifications:', error);
        }
    }

    /**
     * Fetch full notification details and display them
     */
    async fetchAndDisplayNotifications() {
        try {
            const response = await fetch(this.getUrl);
            if (!response.ok) {
                console.error('Failed to get notifications:', response.status);
                return;
            }

            const data = await response.json();
            const notifications = data.notifications;
            const unreadCount = data.unread_count;

            if (notifications && notifications.length > 0) {
                this.displayNotifications(notifications, unreadCount);
            }
        } catch (error) {
            console.error('Error fetching notifications:', error);
        }
    }

    /**
     * Display notifications in the UI
     */
    displayNotifications(notifications, unreadCount) {
        // Update notification count badge
        const notifyCountEl = document.getElementById('notifiCount');
        if (notifyCountEl) {
            notifyCountEl.textContent = unreadCount;
            notifyCountEl.style.display = unreadCount > 0 ? 'block' : 'none';
        }

        // Update notification list
        const notifyListEl = document.getElementById('notify');
        if (notifyListEl) {
            // Clear existing notifications (keep only the header/footer)
            const existingItems = notifyListEl.querySelectorAll('li:not(.header):not(.footer)');
            existingItems.forEach(item => item.remove());

            // Add new notifications
            notifications.forEach(notification => {
                const notifItem = this.createNotificationElement(notification);
                notifyListEl.insertBefore(notifItem, notifyListEl.querySelector('li.footer'));
            });
        }

        console.log(`Displayed ${notifications.length} notifications`);
    }

    /**
     * Create a notification DOM element
     */
    createNotificationElement(notification) {
        const li = document.createElement('li');
        li.className = 'notification-item';
        
        const a = document.createElement('a');
        a.href = `/authentications/notify-detail/${notification.station_codes}`;
        a.className = 'dropdown-item text-wrap';

        const message = document.createElement('div');
        message.className = 'notification-message';
        message.textContent = notification.message;

        const time = document.createElement('small');
        time.className = 'notification-time';
        time.textContent = `${notification.time}`;

        a.appendChild(message);
        a.appendChild(time);
        li.appendChild(a);

        return li;
    }

    /**
     * Clear notification display
     */
    clearNotificationDisplay() {
        const notifyCountEl = document.getElementById('notifiCount');
        if (notifyCountEl) {
            notifyCountEl.textContent = '0';
            notifyCountEl.style.display = 'none';
        }

        const notifyListEl = document.getElementById('notify');
        if (notifyListEl) {
            const existingItems = notifyListEl.querySelectorAll('li:not(.header):not(.footer)');
            existingItems.forEach(item => item.remove());
        }
    }
}

// Initialize the poller when the page loads
document.addEventListener('DOMContentLoaded', function() {
    // Create and start the poller
    const poller = new NotificationPoller({
        pollInterval: 30000, // Check every 30 seconds (reduce unnecessary traffic)
        checkUrl: '/authentications/api/check-unread/',
        getUrl: '/authentications/api/get-unread/'
    });

    // Start polling
    poller.start();

    // Stop polling when user leaves the page
    window.addEventListener('beforeunload', function() {
        poller.stop();
    });

    // Make poller globally accessible if needed
    window.notificationPoller = poller;
});
