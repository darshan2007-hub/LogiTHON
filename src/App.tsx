import React from 'react';
import { BrowserRouter } from 'react-router-dom';
import { AppProvider } from './context/AppContext';
import { AppRoutes } from './routes/AppRoutes';
import { ToastNotification } from './components/common/ToastNotification';

export const App: React.FC = () => {
  return (
    <AppProvider>
      <BrowserRouter>
        <AppRoutes />
        <ToastNotification />
      </BrowserRouter>
    </AppProvider>
  );
};

export default App;
