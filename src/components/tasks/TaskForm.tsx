import React, { useState, useEffect } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { X } from 'lucide-react';
import {
  LogisticsTask,
  Shipment,
  StakeholderRole,
  TaskPriority,
  TaskStatus,
} from '../../types';

interface TaskFormProps {
  open: boolean;
  shipments: Shipment[];
  initialTask?: LogisticsTask | null;
  defaultShipmentId?: string;
  onClose: () => void;
  onSubmit: (payload: {
    shipmentId: string;
    title: string;
    description: string;
    assignedStakeholder: string;
    assignedRole: StakeholderRole;
    dueDate: string;
    priority: TaskPriority;
    status: TaskStatus;
  }) => void;
}

export const TaskForm: React.FC<TaskFormProps> = ({
  open,
  shipments,
  initialTask,
  defaultShipmentId,
  onClose,
  onSubmit,
}) => {
  const [shipmentId, setShipmentId] = useState(
    initialTask?.shipmentId ?? defaultShipmentId ?? shipments[0]?.id ?? ''
  );
  const [title, setTitle] = useState(initialTask?.title ?? '');
  const [description, setDescription] = useState(initialTask?.description ?? '');
  const [assignedStakeholder, setAssignedStakeholder] = useState(
    initialTask?.assignedStakeholder ?? 'Henrik Lindqvist'
  );
  const [assignedRole, setAssignedRole] = useState<StakeholderRole>(
    initialTask?.assignedRole ?? 'freight_forwarder'
  );
  const [dueDate, setDueDate] = useState(initialTask?.dueDate ?? '2026-12-18');
  const [priority, setPriority] = useState<TaskPriority>(
    initialTask?.priority ?? 'High'
  );
  const [status, setStatus] = useState<TaskStatus>(
    initialTask?.status ?? 'Pending'
  );
  const [error, setError] = useState('');

  useEffect(() => {
    if (open) {
      setShipmentId(
        initialTask?.shipmentId ?? defaultShipmentId ?? shipments[0]?.id ?? ''
      );
      setTitle(initialTask?.title ?? '');
      setDescription(initialTask?.description ?? '');
      setAssignedStakeholder(initialTask?.assignedStakeholder ?? 'Henrik Lindqvist');
      setAssignedRole(initialTask?.assignedRole ?? 'freight_forwarder');
      setDueDate(initialTask?.dueDate ?? '2026-12-18');
      setPriority(initialTask?.priority ?? 'High');
      setStatus(initialTask?.status ?? 'Pending');
      setError('');
    }
  }, [open, initialTask, defaultShipmentId, shipments]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) {
      setError('Task title is required.');
      return;
    }
    onSubmit({
      shipmentId,
      title: title.trim(),
      description: description.trim() || 'Coordinate operational handoff.',
      assignedStakeholder: assignedStakeholder.trim() || 'Unassigned',
      assignedRole,
      dueDate,
      priority,
      status,
    });
    onClose();
  };

  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            className="fixed inset-0 bg-[#1A1A1A]/40"
          />
          <motion.div
            initial={{ opacity: 0, scale: 0.96, y: 8 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.96, y: 8 }}
            transition={{ type: 'spring', stiffness: 420, damping: 32 }}
            className="relative z-10 w-full max-w-lg border border-[#DDD8D0] bg-[#FAF8F5] p-6"
          >
            <div className="flex items-center justify-between border-b border-[#DDD8D0] pb-3">
              <h3 className="font-serif text-xl font-semibold text-[#1A1A1A]">
                {initialTask ? 'Edit Operational Task' : 'Create Operational Task'}
              </h3>
              <button
                type="button"
                onClick={onClose}
                className="text-[#77736D] hover:text-[#1A1A1A]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleSubmit} className="mt-4 space-y-4">
              {error && (
                <p className="border border-[#EBBAB0] bg-[#FDF0ED] px-3 py-2 text-xs text-[#B42318]">
                  {error}
                </p>
              )}
              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Related Shipment
                </label>
                <select
                  value={shipmentId}
                  onChange={(e) => setShipmentId(e.target.value)}
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                >
                  {shipments.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.reference} — {s.name}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Task Title *
                </label>
                <input
                  type="text"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g. Submit pre-arrival customs summary"
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                  Description
                </label>
                <textarea
                  rows={2}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Specify handoff instructions or compliance checks..."
                  className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                    Assigned Person
                  </label>
                  <input
                    type="text"
                    value={assignedStakeholder}
                    onChange={(e) => setAssignedStakeholder(e.target.value)}
                    className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                    Stakeholder Role
                  </label>
                  <select
                    value={assignedRole}
                    onChange={(e) => setAssignedRole(e.target.value as StakeholderRole)}
                    className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                  >
                    <option value="exporter">Exporter</option>
                    <option value="freight_forwarder">Freight Forwarder</option>
                    <option value="customs">Customs</option>
                    <option value="shipping_liner">Shipping Liner</option>
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div>
                  <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                    Due Date
                  </label>
                  <input
                    type="date"
                    value={dueDate}
                    onChange={(e) => setDueDate(e.target.value)}
                    className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                    Priority
                  </label>
                  <select
                    value={priority}
                    onChange={(e) => setPriority(e.target.value as TaskPriority)}
                    className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                  >
                    <option value="Urgent">Urgent</option>
                    <option value="High">High</option>
                    <option value="Medium">Medium</option>
                    <option value="Low">Low</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-[#1A1A1A] mb-1">
                    Status
                  </label>
                  <select
                    value={status}
                    onChange={(e) => setStatus(e.target.value as TaskStatus)}
                    className="w-full rounded-sm border border-[#DDD8D0] bg-white px-3 py-2 text-sm text-[#1A1A1A] focus:border-[#1A1A1A] focus:outline-none"
                  >
                    <option value="Pending">Pending</option>
                    <option value="In Progress">In Progress</option>
                    <option value="Under Review">Under Review</option>
                    <option value="Completed">Completed</option>
                    <option value="Blocked">Blocked</option>
                  </select>
                </div>
              </div>

              <div className="flex items-center justify-end gap-2.5 border-t border-[#DDD8D0] pt-4">
                <button
                  type="button"
                  onClick={onClose}
                  className="rounded-sm border border-[#DDD8D0] bg-white px-4 py-2 text-xs font-medium text-[#1A1A1A] hover:bg-[#F0EDE7]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="rounded-sm bg-[#D94E28] px-4 py-2 text-xs font-medium text-white hover:bg-[#BD411F]"
                >
                  {initialTask ? 'Save Changes' : 'Create Task'}
                </button>
              </div>
            </form>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
};
